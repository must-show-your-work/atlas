"""
Boundary + exit-code assertions to kill mutations that swap return
codes, flip comparison operators, or change print-guard polarity.

Each test pins a specific behavior at the value level (exit code 2
vs 1, len() check at boundary, OR vs AND in the page-end guard,
etc.) so the matching mutation operator has nowhere to hide.
"""


# ---------------------------------------------------------------------------
# `atlas show` — argument-count boundaries + exit codes.
# ---------------------------------------------------------------------------


def test_show_zero_args_exit_code(run_atlas):
    """`atlas show` with no positional — exit code 2 (argparse usage
    error → no positional). The CLI surfaces this before reaching
    cmd_show, but the in-process invoker still reports rc=2."""
    r = run_atlas("show")
    # argparse with required positional returns 2.
    assert r.returncode == 2


def test_show_three_args_exit_code(run_atlas):
    """`atlas show` with 3 args — cmd_show explicitly rejects with rc=2."""
    r = run_atlas("show", "a", "b", "c")
    assert r.returncode == 2


def test_show_one_arg_known_decl_exit_code_zero(run_atlas):
    """1-arg form with a real Decl name — exit code 0."""
    r = run_atlas("show", "Mereology.Ch1.«Reflexivity of parthood»")
    assert r.returncode == 0


def test_show_two_arg_known_kind_num_exit_code_zero(run_atlas):
    """2-arg form (kind + num) with a real Commentary — exit code 0."""
    r = run_atlas("show", "axiom", "1.1")
    assert r.returncode == 0


# ---------------------------------------------------------------------------
# `atlas show` — page-range surface (kills OR/AND swap on the page-end guard).
# ---------------------------------------------------------------------------


def test_show_page_only_no_endash(run_atlas):
    """A decl with `page` but no `pages` (`page_end` is null) prints
    `page : <n>` with no en-dash."""
    # All Mereology Commentary blocks set neither page nor pages
    # except 5.5 which uses `pages 100..103`. We don't have a
    # page-only decl in the corpus, so build a query and check
    # via the cypher path instead.
    r = run_atlas("query",
                  "MATCH (c:Commentary) WHERE c.page <> '' AND c.page_end = '' RETURN count(c) AS n")
    assert r.returncode == 0
    # No decls in Mereology have page-only, but the query must
    # parse and run cleanly (kills cypher-string mutations).
    assert "n" in r.stdout


def test_show_page_range_renders_with_endash(run_atlas):
    """`pages 100..103` renders as `page : 100–103` (en-dash).

    The print expression is `f"  page : {pg}" + (f"–{pg_end}" if pg_end else "")`.
    A mutation that swaps the `if pg_end else` to `if not pg_end else`
    would suppress the dash + end value.
    """
    r = run_atlas("show", "theorem", "5.5")
    assert r.returncode == 0
    # Pin both the prefix AND the dashed suffix to nail the ternary.
    assert "page            : 100–103" in r.stdout


# ---------------------------------------------------------------------------
# Output-format pinning — `=== Commentary: <id> ===` header.
# ---------------------------------------------------------------------------


def test_show_commentary_header_format(run_atlas):
    """Header line is exactly `=== Commentary: <id> ===` — three
    equals + space + Commentary: + space + id + space + three
    equals. NumberReplacer / ReplaceBinaryOperator_Add_* mutations
    on the string concatenation would fail this."""
    r = run_atlas("show", "theorem", "5.5")
    assert "=== Commentary: theorem/5.5 ===" in r.stdout


def test_show_decl_header_format(run_atlas):
    """`=== Decl: <name> ===` header line for Decl-form show."""
    r = run_atlas("show", "Mereology.Ch1.«Reflexivity of parthood»")
    assert r.returncode == 0
    assert "=== Decl: Mereology.Ch1.«Reflexivity of parthood» ===" in r.stdout


def test_show_complex_header_format(run_atlas):
    """`=== Complex: <name> (level N) ===` for Complex lookup."""
    r = run_atlas("show", "5.3")
    assert r.returncode == 0
    # Complex `5.3` is level 2.
    assert "=== Complex: 5.3 (level 2) ===" in r.stdout


# ---------------------------------------------------------------------------
# `atlas show` — empty-result handling.
# ---------------------------------------------------------------------------


def test_show_missing_target_exit_code_one(run_atlas):
    """Unknown target → exit 1 (cmd_show's `return 1`)."""
    r = run_atlas("show", "theorem", "999.999")
    assert r.returncode == 1


# ---------------------------------------------------------------------------
# `atlas query` — pin row-count interpretation.
# ---------------------------------------------------------------------------


def test_query_count_exactly_one_row(run_atlas):
    """An aggregating cypher returns exactly 1 row regardless of
    how many entities match. cmd_query iterates rs while
    rs.has_next() and prints each. Mutating `count` shape would
    break."""
    r = run_atlas("query", "MATCH (d:Decl) RETURN count(d) AS n")
    assert r.returncode == 0
    out = r.stdout
    # Header + separator + one data row.
    lines = [l for l in out.splitlines() if l.strip()]
    assert len(lines) == 3, f"expected 3 lines (header / dashes / row), got {len(lines)}: {lines}"


def test_query_specific_row_count(run_atlas):
    """LIMIT N actually returns at most N rows."""
    r = run_atlas("query", "MATCH (d:Decl) RETURN d.name LIMIT 5")
    assert r.returncode == 0
    out = r.stdout
    lines = [l for l in out.splitlines() if l.strip()]
    # Header + separator + 5 data rows.
    assert len(lines) == 7, f"expected 7 lines (header/dashes/5 rows), got {len(lines)}"


def test_query_unknown_cypher_returns_one(run_atlas):
    """Malformed cypher → exit 1 with kuzu error message."""
    r = run_atlas("query", "MATCH not-valid-cypher")
    assert r.returncode == 1


# ---------------------------------------------------------------------------
# `atlas q` — list mode + bundled-query name handling.
# ---------------------------------------------------------------------------


def test_q_no_args_lists(run_atlas):
    """Bare `atlas q` (no name, no --list) auto-lists. Exit 0."""
    r = run_atlas("q")
    assert r.returncode == 0
    assert "Bundled queries:" in r.stdout


def test_q_list_prefix_format(run_atlas):
    """Each listed query is indented with exactly 2 spaces."""
    r = run_atlas("q", "--list")
    assert r.returncode == 0
    # `  chain_depth` for example.
    assert "  chain_depth" in r.stdout
    # Not 3 spaces.
    assert "   chain_depth" not in r.stdout


def test_q_unknown_name_returns_one(run_atlas):
    """Unknown bundled query → exit 1."""
    r = run_atlas("q", "no_such_query")
    assert r.returncode == 1
    assert "no bundled query" in (r.stdout + r.stderr).lower()


# ---------------------------------------------------------------------------
# `atlas refs` — exit codes pinned.
# ---------------------------------------------------------------------------


def test_refs_found_exit_zero(run_atlas):
    """Refs found → exit 0."""
    r = run_atlas("refs", "Mereology.Ch1.«Reflexivity of parthood»", "--incoming")
    assert r.returncode == 0


def test_refs_missing_exit_one(run_atlas):
    """No refs → exit 1."""
    r = run_atlas("refs", "Mereology.NoSuchDecl")
    assert r.returncode == 1


# ---------------------------------------------------------------------------
# `atlas version` — content pinned.
# ---------------------------------------------------------------------------


def test_version_includes_atlas_cli(run_atlas):
    """`atlas version` contains the literal `atlas-cli` token."""
    r = run_atlas("version")
    assert r.returncode == 0
    assert "atlas-cli" in r.stdout


def test_version_includes_atlas_root_path(run_atlas):
    """`atlas version` surfaces the resolved atlas_root path."""
    r = run_atlas("version")
    assert "atlas_root:" in r.stdout
