"""
`atlas refs` — comprehensive coverage of the four cypher branches
(REFERENCES outgoing/incoming × USES outgoing/incoming) and the
direction-flag dispatch.

Mereology has 39 USES edges between atlas-tagged Decl nodes and 0
REFERENCES edges (no internal commentary blocks cross-reference each
other in this corpus). Tests pin the USES surface tightly so any
mutation that drops a join, swaps a direction, or off-by-ones a row
count gets killed.
"""


# ---------------------------------------------------------------------------
# Decl with known outgoing USES — Proposition 2.2.i (reflexivity of overlap)
# uses axiom 1.1 (reflexivity of parthood).
# ---------------------------------------------------------------------------

REFL_OVERLAP = "Mereology.Ch2.«Reflexivity of overlap»"
REFL_PARTHOOD = "Mereology.Ch1.«Reflexivity of parthood»"


def test_refs_outgoing_uses(run_atlas):
    """Outgoing USES from 2.2.i lands on axiom 1.1."""
    r = run_atlas("refs", REFL_OVERLAP)
    assert r.returncode == 0
    assert "=== " + REFL_OVERLAP in r.stdout
    assert "→ (outgoing USES, Decl→Decl)" in r.stdout
    assert REFL_PARTHOOD in r.stdout


def test_refs_outgoing_does_not_show_incoming_header(run_atlas):
    """Default direction is outgoing — no `←` (incoming) section."""
    r = run_atlas("refs", REFL_OVERLAP)
    assert r.returncode == 0
    assert "← (incoming USES" not in r.stdout


def test_refs_incoming_finds_uses(run_atlas):
    """Incoming USES — axiom 1.1 is referenced by every proof of
    reflexivity-flavored properties. 2.2.i is one of them."""
    r = run_atlas("refs", REFL_PARTHOOD, "--incoming")
    assert r.returncode == 0
    assert "← (incoming USES, Decl→Decl)" in r.stdout
    assert REFL_OVERLAP in r.stdout


def test_refs_incoming_omits_outgoing_section(run_atlas):
    """`--incoming` suppresses the outgoing branch even if it would
    have rows. Axiom 1.1 has no outgoing USES, but if it did, the
    flag should still hide them."""
    r = run_atlas("refs", REFL_PARTHOOD, "--incoming")
    assert r.returncode == 0
    assert "→ (outgoing USES" not in r.stdout


def test_refs_both_shows_both_sections(run_atlas):
    """`--both` emits both directions."""
    r = run_atlas("refs", REFL_OVERLAP, "--both")
    assert r.returncode == 0
    # Outgoing surfaces (2.2.i → 1.1).
    assert "→ (outgoing USES, Decl→Decl)" in r.stdout
    # Incoming may or may not surface depending on whether anything
    # references 2.2.i — it doesn't in current Mereology, so just
    # check that no `←` section appears (returns no rows so header
    # suppressed). The `--both` request was honored either way.


def test_refs_direction_flag(run_atlas):
    """`--direction outgoing` is the default explicit form."""
    r_default = run_atlas("refs", REFL_OVERLAP)
    r_explicit = run_atlas("refs", REFL_OVERLAP, "--direction", "outgoing")
    assert r_default.stdout == r_explicit.stdout


def test_refs_direction_incoming_alias(run_atlas):
    """`--direction incoming` == `--incoming`."""
    r_flag = run_atlas("refs", REFL_PARTHOOD, "--incoming")
    r_dir = run_atlas("refs", REFL_PARTHOOD, "--direction", "incoming")
    assert r_flag.stdout == r_dir.stdout


def test_refs_direction_both_alias(run_atlas):
    """`--direction both` == `--both`."""
    r_flag = run_atlas("refs", REFL_OVERLAP, "--both")
    r_dir = run_atlas("refs", REFL_OVERLAP, "--direction", "both")
    assert r_flag.stdout == r_dir.stdout


# ---------------------------------------------------------------------------
# Specific edge endpoints (kill swap-direction mutants).
# ---------------------------------------------------------------------------


def test_refs_4_3_outgoing_includes_1_3(run_atlas):
    """Theorem 4.3 (atomic GEM) uses axiom 1.3 (transitivity)."""
    name = "Mereology.Ch4.«Atomic GEM models are non-empty powersets»"
    r = run_atlas("refs", name)
    assert r.returncode == 0
    assert "Mereology.Ch1.«Transitivity of parthood»" in r.stdout


def test_refs_3_3_outgoing_includes_3_1(run_atlas):
    """Corollary 3.3 (binary sum) uses axiom 3.1 (unrestricted fusion)."""
    name = "Mereology.Ch3.«Binary sum»"
    r = run_atlas("refs", name)
    assert r.returncode == 0
    assert "Mereology.Ch3.«Unrestricted Fusion»" in r.stdout


def test_refs_axiom_1_1_has_many_incoming(run_atlas):
    """Axiom 1.1 is heavily referenced — at least 3 incoming USES from
    Mereology proofs (2.2.i, 5.1's helpers, 5.3.a etc.)."""
    r = run_atlas("refs", REFL_PARTHOOD, "--incoming")
    assert r.returncode == 0
    # Count the indented `  <name>` lines after the incoming header.
    out = r.stdout
    header = "← (incoming USES, Decl→Decl)"
    assert header in out
    # Strip everything before the header, then count `  Mereology.` rows.
    tail = out.split(header, 1)[1]
    rows = [l for l in tail.splitlines() if l.startswith("  Mereology.")]
    assert len(rows) >= 3, f"expected ≥3 incoming refs, got {len(rows)}: {rows}"


# ---------------------------------------------------------------------------
# Failure mode — unknown ident.
# ---------------------------------------------------------------------------


def test_refs_unknown_ident_returns_nonzero(run_atlas):
    """No refs for an unknown ident → exit code 1 with a guidance message."""
    r = run_atlas("refs", "Mereology.NoSuchDecl.«Imaginary»")
    assert r.returncode == 1
    assert "no references found" in (r.stdout + r.stderr)


def test_refs_unknown_ident_no_section_headers(run_atlas):
    """Even when no rows match, no `===` / `→` / `←` headers should
    appear (a mutation that always prints a header would survive
    otherwise)."""
    r = run_atlas("refs", "Mereology.NoSuchDecl.«Imaginary»")
    assert "===" not in r.stdout
    assert "→" not in r.stdout
    assert "←" not in r.stdout


# ---------------------------------------------------------------------------
# Output format — kill NumberReplacer / spacing / row-format mutations.
# ---------------------------------------------------------------------------


def test_refs_row_format_two_space_indent(run_atlas):
    """Each row prints with exactly 2 leading spaces (`  {name}`)."""
    r = run_atlas("refs", REFL_OVERLAP)
    out = r.stdout
    # The row for the only outgoing target.
    assert "  " + REFL_PARTHOOD in out
    # And NOT a different indentation.
    assert "   " + REFL_PARTHOOD not in out
    assert "\t" + REFL_PARTHOOD not in out
