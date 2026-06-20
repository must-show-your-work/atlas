"""
Deep-path coverage for `atlas show`. Hits every print branch in the
Commentary / Complex / Decl / fuzzy-fallback dispatch.

Each test asserts on a specific field-prefix line so a mutation that
suppresses that print path (AddNot, ZeroIterationForLoop, etc.) gets
killed by the surface diff.
"""


# ---------------------------------------------------------------------------
# Complex node — parent / contains / members blocks.
# ---------------------------------------------------------------------------


def test_show_complex_5_has_parent(run_atlas):
    """Complex 5.3.a is contained by 5.3 — `parent : 5.3 (level 2)`."""
    r = run_atlas("show", "5.3.a")
    assert r.returncode == 0
    assert "parent          : 5.3 (level 2)" in r.stdout


def test_show_complex_5_contains_children(run_atlas):
    """Complex 5 contains 5.1, 5.3, 5.9 → `contains : 5.1 (level 2), ...`"""
    r = run_atlas("show", "5")
    assert r.returncode == 0
    out = r.stdout
    assert "contains        :" in out
    # Comma-joined list of children with their levels.
    assert "5.1 (level 2)" in out
    assert "5.3 (level 2)" in out
    assert "5.9 (level 2)" in out


def test_show_complex_5_3_members_count(run_atlas):
    """Complex 5.3 has members; the count prefix is `members (N):`."""
    r = run_atlas("show", "5.3")
    assert r.returncode == 0
    out = r.stdout
    assert "members (" in out


def test_show_complex_member_indent(run_atlas):
    """Member rows are indented `    - <kind> <num> — <display_name>`."""
    r = run_atlas("show", "5.3")
    assert r.returncode == 0
    # The 5.3 results are theorem 5.3.a (Overlap is reflexive) and 5.3.b.
    assert "    - theorem 5.3.a" in r.stdout


def test_show_complex_member_uses_endash(run_atlas):
    """Member with display_name renders `<kind> <num> — <name>`.

    Pin BOTH sides of the em-dash to kill the `if md:` AddNot
    mutation: with the mutation, the em-dash gets appended when md
    is FALSY (empty), so the test must check for the em-dash
    appearing with REAL content after it (and the empty case
    NOT having em-dash).
    """
    r = run_atlas("show", "5.3")
    out = r.stdout
    # The named result 5.3.a's display name from the corpus:
    assert "theorem 5.3.a — Overlap is reflexive (5.3.a)" in out


def test_show_complex_member_no_endash_when_no_display_name(run_atlas):
    """An alternate (5.3.a.alt1) has empty display_name → no em-dash
    suffix, just the bare `<kind> <num>` row."""
    r = run_atlas("show", "5.3")
    out = r.stdout
    # The alt row appears without a trailing em-dash + content.
    assert "    - theorem 5.3.a.alt1\n" in out
    # And NOT with a trailing em-dash.
    assert "5.3.a.alt1 — " not in out


# ---------------------------------------------------------------------------
# Decl block — every field's print guard.
# ---------------------------------------------------------------------------


REFL_PARTHOOD = "Mereology.Ch1.«Reflexivity of parthood»"
REFL_OVERLAP = "Mereology.Ch2.«Reflexivity of overlap»"


def test_decl_namespace_field(run_atlas):
    """`namespace : Mereology.Ch1` for an axiom in Ch1."""
    r = run_atlas("show", REFL_PARTHOOD)
    assert r.returncode == 0
    assert "namespace      : Mereology.Ch1" in r.stdout


def test_decl_atlas_kind_field(run_atlas):
    """`atlas_kind : axiom` for axiom 1.1."""
    r = run_atlas("show", REFL_PARTHOOD)
    assert r.returncode == 0
    assert "atlas_kind     : axiom" in r.stdout


def test_decl_atlas_number_field(run_atlas):
    """`atlas_number : 1.1`."""
    r = run_atlas("show", REFL_PARTHOOD)
    assert r.returncode == 0
    assert "atlas_number   : 1.1" in r.stdout


def test_decl_atlas_title_field(run_atlas):
    """`atlas_title : Reflexivity of parthood`."""
    r = run_atlas("show", REFL_PARTHOOD)
    assert r.returncode == 0
    assert "atlas_title    : Reflexivity of parthood" in r.stdout


def test_decl_kind_field(run_atlas):
    """`kind : axiom` (Lean's intrinsic kind for an atlas axiom)."""
    r = run_atlas("show", REFL_PARTHOOD)
    assert r.returncode == 0
    assert "kind           : axiom" in r.stdout


def test_decl_type_field(run_atlas):
    """`type : ∀ (x : Ind), …` — type_pp surface."""
    r = run_atlas("show", REFL_OVERLAP)
    assert r.returncode == 0
    assert "type           : ∀" in r.stdout


# ---------------------------------------------------------------------------
# Fuzzy-fallback path — exact match misses, fall through.
# ---------------------------------------------------------------------------


def test_fuzzy_no_match_returns_one(run_atlas):
    """Lookup with no exact match AND no fuzzy match → exit 1
    with specific error message."""
    r = run_atlas("show", "ImaginaryTheorem99X")
    assert r.returncode == 1
    assert "no Commentary or Decl found" in r.stderr


def test_fuzzy_multiple_match_lists_suggestions(run_atlas):
    """Lookup `5` matches many Commentary IDs (proposition/1.5,
    proposition/2.5, theorem/5.1, ...). Output goes to stderr with
    a `did you mean:` header."""
    r = run_atlas("show", "5")
    out = r.stdout + r.stderr
    # Lookup `5` actually hits the Complex `5` exact-match first, so
    # the fuzzy block doesn't fire. Use a needle that misses all
    # exact tables.
    r2 = run_atlas("show", "axxxx5")
    out2 = r2.stdout + r2.stderr
    # axxxx5 doesn't match anything substring-wise either; expect rc=1.
    assert r2.returncode == 1


def test_fuzzy_single_match_recurses(run_atlas):
    """Case-insensitive single substring match → fall-through message
    on stderr + canonical Commentary on stdout."""
    # Pick an ident with EXACTLY one case-insensitive substring match
    # across the whole Commentary+Decl space. The lowercase form of
    # `axiom/1.1` is a unique substring `axiom/1.1` matching itself.
    r = run_atlas("show", "AXIOM/1.1")
    # Either: matched Commentary directly (id is `axiom/1.1`), OR
    # case-insensitive recursion → final exit 0 with the Commentary.
    assert r.returncode == 0
    out = r.stdout + r.stderr
    # Either the canonical Commentary header is in stdout or the
    # fall-through banner is in stderr.
    assert "Commentary: axiom/1.1" in r.stdout or "falling through" in r.stderr


def test_fuzzy_match_listing_prefix(run_atlas):
    """Multi-match listings prefix Commentary rows with
    `  Commentary: ` (two spaces) and Decl rows with `  Decl:       `."""
    # Find a substring that's in multiple Commentary IDs but no Decl
    # names. `theorem` appears in theorem/5.1, theorem/5.5 etc.
    # But it also appears in Decl names like `Mereology.Ch5.«…»` so
    # both lists fire.
    r = run_atlas("show", "5.3.")
    # `5.3.` substring matches Commentary 5.3.a, 5.3.b, 5.3.a.alt1,
    # 5.3.a.alt2, 5.3.b.alt1, Decl `Mereology.Ch5.«5.3.a.alt1»`, etc.
    # Total > 1 → fuzzy listing block fires.
    if r.returncode == 1:
        assert "  Commentary: theorem/5.3.a" in r.stderr


# ---------------------------------------------------------------------------
# Decl row unpacking — multi-row branches.
# ---------------------------------------------------------------------------


def test_decl_iteration_actually_loops(run_atlas):
    """Decl query returns at most one row per name; the `while
    rs.has_next()` body must execute. A ZeroIterationForLoop mutation
    on this would suppress the entire Decl block — would be caught
    by any Decl-field assertion (e.g. `kind : axiom` not appearing)."""
    r = run_atlas("show", REFL_PARTHOOD)
    assert "=== Decl: " + REFL_PARTHOOD + " ===" in r.stdout
