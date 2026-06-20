"""
Negative-side assertions for `atlas show` print guards.

Tests above (`test_mining_surfaces.py`, `test_show_deep.py`) assert
that a field APPEARS when its truthy value is present. They don't
catch `if X:` → `if not X:` mutations on guards for FALSY values,
because the field still appears (just for the wrong rows).

These tests pin the absence: for a decl where the flag is False,
the corresponding line MUST NOT appear in the show output.
"""


# 5.10 (Conjectural pure-sorry): is_proposition=True, is_noncomputable=False,
# has_sorry=True, doc=empty, extends=empty
PURE_SORRY = "Mereology.Ch5.«Conjectural pure-sorry»"

# Axiom 1.1: is_proposition=False (its type is Prop but axioms aren't
# is_prop-true), is_noncomputable=False, has_sorry=False, doc=empty
REFL_PARTHOOD = "Mereology.Ch1.«Reflexivity of parthood»"


def test_show_is_noncomputable_absent_when_false(run_atlas):
    """Theorem 5.10 has is_noncomputable=False → `is_noncomputable:`
    line MUST NOT appear (a mutation `if nc:` → `if not nc:` would
    surface this line for computable decls)."""
    r = run_atlas("show", PURE_SORRY)
    assert r.returncode == 0
    assert "is_noncomputable" not in r.stdout


def test_show_doc_absent_when_empty(run_atlas):
    """5.10 has no docstring → `doc :` line MUST NOT appear."""
    r = run_atlas("show", PURE_SORRY)
    assert r.returncode == 0
    assert "  doc            :" not in r.stdout


def test_show_extends_absent_when_empty(run_atlas):
    """5.10 is a theorem, not a structure → `extends :` line MUST
    NOT appear (extends column is empty)."""
    r = run_atlas("show", PURE_SORRY)
    assert r.returncode == 0
    assert "  extends        :" not in r.stdout


def test_show_axiom_has_sorry_absent(run_atlas):
    """Axiom 1.1 has has_sorry=False → no `has_sorry:` line."""
    r = run_atlas("show", REFL_PARTHOOD)
    assert r.returncode == 0
    assert "has_sorry" not in r.stdout


def test_show_definition_is_proposition_absent(run_atlas):
    """`Overlap` is a definition with type `Ind → Ind → Prop` —
    is_proposition on the definition itself is False (the def's
    type is a function returning Prop, not a Prop). So
    `is_proposition :` line MUST NOT appear."""
    r = run_atlas("show", "Mereology.Ch2.Overlap")
    assert r.returncode == 0
    assert "is_proposition" not in r.stdout


# ---------------------------------------------------------------------------
# Commentary `(none)` defaults — `or '(none)'` swap mutations.
# ---------------------------------------------------------------------------


def test_commentary_external_target_none_for_internal_block(run_atlas):
    """For a Commentary with no external_target, the field renders
    `external_target : (none)` — kills the `ext or '(none)'` →
    `ext and '(none)'` mutation (would render as empty string)."""
    r = run_atlas("show", "axiom", "1.1")
    assert r.returncode == 0
    assert "external_target : (none)" in r.stdout


def test_commentary_decl_field_populated(run_atlas):
    """For an internal Commentary, `decl` field carries the resolved
    Lean ident — must show the actual name, not `(none)`.

    Inverse of the test above: when the value IS truthy, the
    `or '(none)'` default does NOT kick in. Kills `ext or '(none)'`
    swap to `ext and ext` — would print `(none)` for truthy decls."""
    r = run_atlas("show", "axiom", "1.1")
    out = r.stdout
    assert "decl            : Mereology.Ch1.«Reflexivity of parthood»" in out
    # `decl : (none)` must NOT appear for this Commentary.
    assert "decl            : (none)" not in out


def test_commentary_external_decl_populated(run_atlas):
    """For the `atlas commentary for Nat` block, decl IS populated
    (with the external target name)."""
    r = run_atlas("show", "Nat")
    assert r.returncode == 0
    assert "decl            : Nat" in r.stdout
    assert "decl            : (none)" not in r.stdout


# ---------------------------------------------------------------------------
# Commentary `(none)` for target_kind/num — these are always populated
# in Mereology, so the `or '(none)'` survives. Test using fake conn
# to inject empty values.
# ---------------------------------------------------------------------------


def test_show_target_kind_none_when_empty(monkeypatch):
    """A Commentary row with empty target_kind renders the
    `target_kind : (none)` default."""
    import argparse
    import io
    from contextlib import redirect_stdout, redirect_stderr
    import scripts.atlas as atlas_mod

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)

    # Fields: id, target_kind, target_num, external_target, decl,
    #         page, page_end, display_name, preface, notes, tags,
    #         aliases, alias_refs, suppressed.
    canned = (
        "fake-id", "", "", "", "",          # id, tk, tn, ext, decl
        "", "", "", "", "", "",             # pg, pg_end, name, preface, notes, tags
        "", "", False                        # aliases, alias_refs, suppressed
    )

    class _FakeConn:
        def execute(self, q, params=None):
            if "MATCH (c:Commentary)" in q and "WHERE" in q:
                return _FakeRS([canned])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))

    args = argparse.Namespace(target=["fake-id"], func=None)
    buf_out, buf_err = io.StringIO(), io.StringIO()
    with redirect_stdout(buf_out), redirect_stderr(buf_err):
        rc = atlas_mod.cmd_show(args)
    assert rc == 0
    out = buf_out.getvalue()
    # All five top fields default to `(none)` for the empty canned row.
    assert "target_kind     : (none)" in out
    assert "target_num      : (none)" in out
    assert "external_target : (none)" in out
    assert "decl            : (none)" in out
