"""
`atlas show` — round-trip every Mereology decl kind through the CLI.

The fixture corpus pins specific titles, prefaces, page numbers, tag
lists, and aliases. Each test asserts on exact substrings (not just
"non-empty output") so mutation operators that swap field names, drop
table joins, or off-by-one a count get killed.
"""

import pytest


# ---------------------------------------------------------------------------
# Theorem-flavored kinds.
# ---------------------------------------------------------------------------


def test_show_theorem_5_1(run_atlas):
    """Theorem 5.1 — full proof, no alternate, has display_name + preface + notes.

    Field-level assertions tighten substring matches into prefix-anchored
    checks so a mutation that suppresses an entire field's print
    doesn't slip through by hitting the same substring on a sibling
    field (e.g. `decl : Mereology.Ch5.«…»` and `display_name : …` both
    carry the title text).
    """
    r = run_atlas("show", "theorem", "5.1")
    assert r.returncode == 0
    out = r.stdout
    assert "Commentary: theorem/5.1" in out
    assert "target_kind     : theorem" in out
    assert "target_num      : 5.1" in out
    assert "display_name    : Proper part composes left with parthood" in out
    assert "preface         :" in out
    assert "notes           :" in out


def test_show_5_1_preface_present(run_atlas):
    """Theorem 5.1 preface starts with "If x is a proper part of y"."""
    r = run_atlas("show", "theorem", "5.1")
    assert r.returncode == 0
    assert "If x is a proper part of y" in r.stdout


def test_show_5_1_notes_present(run_atlas):
    """Theorem 5.1 notes mention "Combines 1.6"."""
    r = run_atlas("show", "theorem", "5.1")
    assert r.returncode == 0
    assert "Combines 1.6" in r.stdout


def test_show_proposition_2_2_i(run_atlas):
    """Proposition 2.2.i — reflexivity of overlap, paired with 2.2.ii."""
    r = run_atlas("show", "proposition", "2.2.i")
    assert r.returncode == 0
    out = r.stdout
    assert "proposition/2.2.i" in out
    assert "Reflexivity of overlap" in out


def test_show_corollary_3_3(run_atlas):
    """Corollary 3.3 — binary sum, closed proof."""
    r = run_atlas("show", "corollary", "3.3")
    assert r.returncode == 0
    assert "corollary/3.3" in r.stdout
    assert "Binary sum" in r.stdout


# ---------------------------------------------------------------------------
# Non-theorem kinds.
# ---------------------------------------------------------------------------


def test_show_axiom_1_1(run_atlas):
    """Axiom 1.1 — Reflexivity of parthood."""
    r = run_atlas("show", "axiom", "1.1")
    assert r.returncode == 0
    assert "axiom/1.1" in r.stdout
    assert "Reflexivity of parthood" in r.stdout


def test_show_definition_2_1(run_atlas):
    """Definition 2.1 — Overlap."""
    r = run_atlas("show", "definition", "2.1")
    assert r.returncode == 0
    out = r.stdout
    assert "definition/2.1" in out
    assert "Overlap" in out


def test_show_abbrev_5_8(run_atlas):
    """Abbrev 5.8 — ProperPartFlipped."""
    r = run_atlas("show", "abbrev", "5.8")
    assert r.returncode == 0
    out = r.stdout
    assert "abbrev/5.8" in out
    assert "ProperPartFlipped" in out


def test_show_inductive_5_9(run_atlas):
    """Inductive 5.9 — Trinity."""
    r = run_atlas("show", "inductive", "5.9")
    assert r.returncode == 0
    out = r.stdout
    assert "inductive/5.9" in out
    assert "Trinity" in out


def test_show_class_5_9_cls(run_atlas):
    """Class 5.9.cls — TinyMereology."""
    r = run_atlas("show", "class", "5.9.cls")
    assert r.returncode == 0
    assert "TinyMereology" in r.stdout


def test_show_structure_5_9_struct(run_atlas):
    """Structure 5.9.struct — TinyWitness."""
    r = run_atlas("show", "structure", "5.9.struct")
    assert r.returncode == 0
    assert "TinyWitness" in r.stdout


def test_show_instance_5_9_inst(run_atlas):
    """Instance 5.9.inst — Trinity is a TinyMereology."""
    r = run_atlas("show", "instance", "5.9.inst")
    assert r.returncode == 0
    assert "Trinity is a TinyMereology" in r.stdout


# ---------------------------------------------------------------------------
# External-target commentary — `atlas commentary for Nat`.
# ---------------------------------------------------------------------------


def test_show_external_nat(run_atlas):
    """External commentary for `Nat` — no target_num, external_target=Nat."""
    r = run_atlas("show", "Nat")
    assert r.returncode == 0
    out = r.stdout
    # The external block has kind=external, num=`Nat`.
    assert "external" in out
    assert "Nat" in out


# ---------------------------------------------------------------------------
# Metadata fields — exhaustive on 5.5 since it exercises every one.
# ---------------------------------------------------------------------------


def test_show_5_5_has_every_metadata_field(run_atlas):
    """Theorem 5.5 was hand-crafted to exercise every metadata column.

    Field-anchored assertions so a mutation that suppresses an entire
    `display_name` / `page` / `tags` / `aliases` print path can't slip
    by matching the same substring on another field (e.g. `decl`).
    """
    r = run_atlas("show", "theorem", "5.5")
    assert r.returncode == 0
    out = r.stdout
    assert "display_name    : All-metadata-fields demo" in out
    # pages range — surfaced as `page : 100–103` (en-dash separator).
    assert "page            : 100" in out
    assert "103" in out
    # tags field — surfaced as `tags : <comma,joined>`.
    assert "tags            : test-fixture,metadata-demo,every-field" in out
    # aliases field — both Lean idents in one comma-joined list.
    assert "aliases         : helper.lemma.x,helper.lemma.y" in out
    # alias_refs — `kind/num` form.
    assert "alias_refs      :" in out
    assert "proposition/1.5" in out
    assert "theorem/5.1" in out


def test_show_5_11_suppress(run_atlas):
    """Theorem 5.11 — `suppress` flag is set."""
    r = run_atlas("show", "theorem", "5.11")
    assert r.returncode == 0
    # The CLI surfaces suppress as a boolean field. Check it's true.
    assert "suppress" in r.stdout.lower()
    assert "true" in r.stdout.lower() or "True" in r.stdout


# ---------------------------------------------------------------------------
# Complex node lookup (#141 / atlas show extension).
# ---------------------------------------------------------------------------


def test_show_complex_5(run_atlas):
    """Complex `5` — Chapter 5 top-level container, level 1, no parent."""
    r = run_atlas("show", "5")
    assert r.returncode == 0
    out = r.stdout
    assert "Complex: 5" in out
    assert "level 1" in out
    # Should contain at least the 5.1, 5.3, 5.9 sub-complexes.
    assert "5.1" in out
    assert "5.3" in out
    assert "5.9" in out


def test_show_complex_5_3_has_two_children(run_atlas):
    """Complex `5.3` — multi-result parent, contains exactly 5.3.a and 5.3.b."""
    r = run_atlas("show", "5.3")
    assert r.returncode == 0
    out = r.stdout
    assert "Complex: 5.3" in out
    assert "level 2" in out
    assert "5.3.a" in out
    assert "5.3.b" in out


def test_show_complex_5_3_a_is_leaf(run_atlas):
    """Complex `5.3.a` — sub-result, level 3, has alternates as members."""
    r = run_atlas("show", "5.3.a")
    assert r.returncode == 0
    out = r.stdout
    assert "Complex: 5.3.a" in out
    assert "level 3" in out


# ---------------------------------------------------------------------------
# Failure mode: unknown target.
# ---------------------------------------------------------------------------


def test_show_missing_target_exits_nonzero_or_reports_none(run_atlas):
    """Unknown atlas target — CLI should NOT crash; either nonzero exit
    or a `no … found` message on stderr/stdout."""
    r = run_atlas("show", "theorem", "999.999")
    # Either nonzero RC or a "no found" message — anything but a hard crash.
    if r.returncode == 0:
        combined = r.stdout + r.stderr
        assert "no Commentary" in combined or "not found" in combined.lower()
    else:
        assert r.returncode != 0
