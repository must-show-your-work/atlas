"""
One test per surviving mutant. Either kills the mutation or
documents why the survivor is a true equivalent (in which case
the pragma sits on the source line and this file has no test).

Each test header references the line number + operator from the
last cosmic-ray sweep so future readers can map the test back to
the mutation it kills.
"""

from __future__ import annotations

import argparse
import io
import os
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace

import pytest


# ---------------------------------------------------------------------------
# L132 _run_sub: `if rc != 0:` — diagnostic message guard. The function
# returns the same rc regardless of the print, so the kill needs to
# pin the diagnostic text.
# ---------------------------------------------------------------------------


def test_run_sub_prints_failure_diagnostic_on_nonzero(monkeypatch, tmp_path):
    """A failing subprocess produces `[atlas dump] <label> failed (rc=N)`
    on stderr. A mutation flipping the `!= 0` check would suppress
    or wrongly emit this message."""
    import scripts.atlas as atlas_mod
    monkeypatch.setenv("ATLAS_BLUEPRINT_DIR", str(tmp_path))

    def fake_run(cmd, **kw):
        return SimpleNamespace(returncode=7)

    monkeypatch.setattr(atlas_mod.subprocess, "run", fake_run)
    ns = argparse.Namespace(
        target="Mereology", sha=None, watch=False, no_tactics=True, func=None
    )
    err = io.StringIO()
    with redirect_stderr(err):
        atlas_mod.cmd_dump(ns)
    # Stage 1 (lake build) returns 7 → diagnostic prints with the rc.
    assert "[atlas dump] lake build failed (rc=7)" in err.getvalue()


def test_run_sub_no_diagnostic_on_zero(monkeypatch, tmp_path):
    """Inverse — when rc=0, the `failed (rc=...)` line MUST NOT appear.
    Kills `if rc != 0` → `if rc == 0` swap which would print on success."""
    import scripts.atlas as atlas_mod
    monkeypatch.setenv("ATLAS_BLUEPRINT_DIR", str(tmp_path))

    def fake_run(cmd, **kw):
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(atlas_mod.subprocess, "run", fake_run)
    ns = argparse.Namespace(
        target="Mereology", sha=None, watch=False, no_tactics=True, func=None
    )
    err = io.StringIO()
    with redirect_stderr(err):
        atlas_mod.cmd_dump(ns)
    assert "failed (rc=" not in err.getvalue()


# ---------------------------------------------------------------------------
# L171 cmd_dump: `if rc != 0: return rc` after ingest. The parametrized
# negative-rc test (test_remaining_survivors.py) already covers the no-
# tactics ingest stage (index 3). The mutation specifically on line 171
# is the ingest-with-tactics case (stage 4) which IS covered there too,
# so this is a re-pin to make the line→test mapping explicit.
# ---------------------------------------------------------------------------


def test_dump_ingest_with_tactics_negative_rc_propagates(monkeypatch, tmp_path):
    """Negative rc from ingest (stage 4 with tactics enabled) must
    propagate. Pins line 171 specifically."""
    import scripts.atlas as atlas_mod
    monkeypatch.setenv("ATLAS_BLUEPRINT_DIR", str(tmp_path))
    rcs = [0, 0, 0, 0, -11]  # ingest fails with -11

    def fake_run(cmd, **kw):
        i = fake_run.calls
        fake_run.calls += 1
        return SimpleNamespace(returncode=rcs[i] if i < len(rcs) else 0)
    fake_run.calls = 0

    monkeypatch.setattr(atlas_mod.subprocess, "run", fake_run)
    ns = argparse.Namespace(
        target="Mereology", sha=None, watch=False, no_tactics=False, func=None
    )
    rc = atlas_mod.cmd_dump(ns)
    assert rc == -11
    assert fake_run.calls == 5


# ---------------------------------------------------------------------------
# L365 cmd_refs outgoing REFERENCES row format: when dext == did, the
# parenthesized external is OMITTED. Kills the `dext != did` comparison
# swap by exercising the omission case.
# ---------------------------------------------------------------------------


def test_refs_outgoing_row_omits_parens_when_dext_equals_did(monkeypatch):
    """Outgoing REFERENCES row where dst.id and dst.external_target are
    the SAME string → no `(...)` annotation in the output."""
    import scripts.atlas as atlas_mod

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)

    class _FakeConn:
        def execute(self, q, params=None):
            if "REFERENCES" in q and "s.id" in q and "WHERE s.id" in q:
                return _FakeRS([("Equiv.Perm", "Equiv.Perm")])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    ns = argparse.Namespace(ident="src", direction="outgoing", func=None)
    out = io.StringIO()
    with redirect_stdout(out):
        rc = atlas_mod.cmd_refs(ns)
    assert rc == 0
    text = out.getvalue()
    # The row appears bare — no `(Equiv.Perm)` parenthesized.
    assert "  Equiv.Perm\n" in text
    assert "(Equiv.Perm)" not in text


# ---------------------------------------------------------------------------
# L376 cmd_refs incoming REFERENCES: `found_any = True` — kills the
# ReplaceTrueWithFalse mutation by asserting rc=0 (incoming hits return
# 0, not 1).
# ---------------------------------------------------------------------------


def test_refs_incoming_references_hit_returns_zero(monkeypatch):
    """Incoming REFERENCES with rows → rc=0 (because `found_any = True`).
    A `found_any = False` mutation would cause the function to fall
    through to the `not found_any` branch and return 1."""
    import scripts.atlas as atlas_mod

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)

    class _FakeConn:
        def execute(self, q, params=None):
            if "REFERENCES" in q and "WHERE d.id" in q:
                return _FakeRS([("src-id", "src-ext")])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    ns = argparse.Namespace(ident="target", direction="incoming", func=None)
    out = io.StringIO()
    with redirect_stdout(out):
        rc = atlas_mod.cmd_refs(ns)
    assert rc == 0


# ---------------------------------------------------------------------------
# L379 cmd_refs incoming row format: same `sext != sid` guard for
# incoming.
# ---------------------------------------------------------------------------


def test_refs_incoming_row_omits_parens_when_sext_equals_sid(monkeypatch):
    """Same as the outgoing case (L365) but for the incoming row
    format (line 379)."""
    import scripts.atlas as atlas_mod

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)

    class _FakeConn:
        def execute(self, q, params=None):
            if "REFERENCES" in q and "WHERE d.id" in q:
                return _FakeRS([("Equiv.Perm", "Equiv.Perm")])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    ns = argparse.Namespace(ident="target", direction="incoming", func=None)
    out = io.StringIO()
    with redirect_stdout(out):
        atlas_mod.cmd_refs(ns)
    text = out.getvalue()
    assert "  Equiv.Perm\n" in text
    assert "(Equiv.Perm)" not in text


# ---------------------------------------------------------------------------
# L448 cmd_show `targets[0]` index. NumberReplacer changes 0 to 1; a
# 1-element list would IndexError. Already half-covered by
# test_show_one_arg_does_not_raise but that test goes through main()
# which catches SystemExit but not IndexError. Direct cmd_show call:
# ---------------------------------------------------------------------------


def test_cmd_show_one_arg_indexes_zero(monkeypatch):
    """Direct cmd_show with a 1-element target list: targets[0] is the
    only valid index. A mutation to targets[1] IndexErrors."""
    import scripts.atlas as atlas_mod

    class _Empty:
        def execute(self, *a, **kw): return _EmptyRS()
    class _EmptyRS:
        def has_next(self): return False
        def get_next(self): raise RuntimeError
        def get_column_names(self): return []

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _Empty()))
    ns = argparse.Namespace(target=["just-one-arg"], func=None)
    # Must not IndexError.
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        atlas_mod.cmd_show(ns)


# ---------------------------------------------------------------------------
# L635 / L639 cmd_show fuzzy `rs.get_next()[0]`. NumberReplacer on 0;
# `[1]` IndexErrors on the 1-tuples returned. The test_show_fuzzy
# tests cover this — re-pin here for the line.
# ---------------------------------------------------------------------------


def test_fuzzy_cmt_get_next_index_zero(monkeypatch):
    """L635 — `cmt_ids.append(rs.get_next()[0])`. With mutation to [1],
    the 1-tuple IndexErrors."""
    import scripts.atlas as atlas_mod

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)
        def get_column_names(self): return []

    class _FakeConn:
        def execute(self, q, params=None):
            if "MATCH (c:Commentary) RETURN c.id" in q:
                return _FakeRS([("any-id",), ("another",)])
            if "MATCH (d:Decl) RETURN d.name" in q:
                return _FakeRS([])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    ns = argparse.Namespace(target=["xx"], func=None)
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        atlas_mod.cmd_show(ns)  # must not IndexError


def test_fuzzy_decl_get_next_index_zero(monkeypatch):
    """L639 — `decl_names.append(rs.get_next()[0])`. Same shape as
    L635 but on the Decl loop."""
    import scripts.atlas as atlas_mod

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)
        def get_column_names(self): return []

    class _FakeConn:
        def execute(self, q, params=None):
            if "MATCH (d:Decl) RETURN d.name" in q:
                return _FakeRS([("name-a",), ("name-b",)])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    ns = argparse.Namespace(target=["yy"], func=None)
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        atlas_mod.cmd_show(ns)


# ---------------------------------------------------------------------------
# L653 cmd_show canonical recursion: `cmt_hits[0] if cmt_hits else
# decl_hits[0]`. Two NumberReplacer mutations on each `0`.
# ---------------------------------------------------------------------------


def test_fuzzy_single_cmt_canonical_picks_zero_index(monkeypatch):
    """Single Commentary hit → canonical is cmt_hits[0]. Mutation
    cmt_hits[1] IndexErrors on the 1-element list."""
    import scripts.atlas as atlas_mod
    canonical = "exact-id-match"

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)
        def get_column_names(self): return []

    class _FakeConn:
        def execute(self, q, params=None):
            if "WHERE c.id = $lid OR c.external_target = $lid" in q:
                lid = (params or {}).get("lid", "")
                if lid == canonical:
                    return _FakeRS([(lid,) + ("",) * 12 + (False,)])
                return _FakeRS([])
            if "MATCH (c:Commentary) RETURN c.id" in q:
                return _FakeRS([(canonical,)])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    ns = argparse.Namespace(target=["xx"], func=None)
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        atlas_mod.cmd_show(ns)  # must not IndexError


def test_fuzzy_single_decl_canonical_picks_zero_index(monkeypatch):
    """Single Decl hit, no Commentary → canonical = decl_hits[0].
    Mutation [1] IndexErrors."""
    import scripts.atlas as atlas_mod
    canonical = "decl-canonical"

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)
        def get_column_names(self): return []

    class _FakeConn:
        def execute(self, q, params=None):
            if "MATCH (d:Decl {name: $name})" in q:
                name = (params or {}).get("name", "")
                if name == canonical:
                    row = (name,) + ("",) * 11 + (None,) * 4 + (0, "", "", 0, "")
                    return _FakeRS([row])
                return _FakeRS([])
            if "MATCH (d:Decl) RETURN d.name" in q:
                return _FakeRS([(canonical,)])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    ns = argparse.Namespace(target=["yy"], func=None)
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        atlas_mod.cmd_show(ns)  # must not IndexError


# ---------------------------------------------------------------------------
# L742 build_parser `--port` default. Parse via the builder directly so
# the actual default value gets pinned (not the help-text string which
# was the tautology in the prior test).
# ---------------------------------------------------------------------------


def test_serve_port_default_value():
    """`parser.parse_args(['serve'])` produces a Namespace with
    `port == 8765`. Pins the literal default, not the help text."""
    import scripts.atlas as atlas_mod
    parser = atlas_mod.build_parser()
    args = parser.parse_args(["serve"])
    assert args.port == 8765


# ---------------------------------------------------------------------------
# L132 NotEq_Gt: `if rc != 0` vs `if rc > 0`. Diverges only for negative
# rc. Pin via a fake subprocess that returns rc=-1.
# ---------------------------------------------------------------------------


def test_run_sub_prints_diagnostic_on_negative_rc(monkeypatch, tmp_path):
    """For a subprocess returning rc=-1, the `failed (rc=-1)`
    diagnostic must appear. Kills `if rc != 0` → `if rc > 0` (the
    latter is False for negative rcs)."""
    import scripts.atlas as atlas_mod
    monkeypatch.setenv("ATLAS_BLUEPRINT_DIR", str(tmp_path))

    def fake_run(cmd, **kw):
        return SimpleNamespace(returncode=-1)

    monkeypatch.setattr(atlas_mod.subprocess, "run", fake_run)
    ns = argparse.Namespace(
        target="Mereology", sha=None, watch=False, no_tactics=True, func=None
    )
    err = io.StringIO()
    with redirect_stderr(err):
        atlas_mod.cmd_dump(ns)
    assert "failed (rc=-1)" in err.getvalue()


# ---------------------------------------------------------------------------
# L171 NumberReplacer on `if rc != 0`: mutations to other constants.
# Mutating `0` to `1` lets rc=1 fall through; mutating to `-1` lets
# rc=-1 fall through. Two parametrized tests.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("ingest_rc", [1, -1])
def test_dump_ingest_specific_rc_propagates(monkeypatch, tmp_path, ingest_rc):
    """For both rc=1 and rc=-1 on ingest stage, cmd_dump must return
    that rc. Kills NumberReplacer mutations on `if rc != 0` that
    change the comparison constant to 1 or -1."""
    import scripts.atlas as atlas_mod
    monkeypatch.setenv("ATLAS_BLUEPRINT_DIR", str(tmp_path))
    rcs = [0, 0, 0, ingest_rc]  # only ingest fails

    def fake_run(cmd, **kw):
        i = fake_run.calls
        fake_run.calls += 1
        return SimpleNamespace(returncode=rcs[i] if i < len(rcs) else 0)
    fake_run.calls = 0

    monkeypatch.setattr(atlas_mod.subprocess, "run", fake_run)
    ns = argparse.Namespace(
        target="Mereology", sha=None, watch=False, no_tactics=True, func=None
    )
    rc = atlas_mod.cmd_dump(ns)
    assert rc == ingest_rc


# ---------------------------------------------------------------------------
# L365 cmd_refs `dext != did` outgoing: kill `<` and `is not` mutations.
# ---------------------------------------------------------------------------


def test_refs_outgoing_row_omits_parens_for_lt_alphabetic_did(monkeypatch):
    """dext > did lexicographically: original `dext != did` is True (parens
    added); mutation `dext < did` is False (no parens). Pin parens
    presence for the original behavior."""
    import scripts.atlas as atlas_mod

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)

    class _FakeConn:
        def execute(self, q, params=None):
            if "REFERENCES" in q and "WHERE s.id" in q:
                # dext="z", did="a" → z > a lexicographically.
                return _FakeRS([("a", "z")])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    ns = argparse.Namespace(ident="src", direction="outgoing", func=None)
    out = io.StringIO()
    with redirect_stdout(out):
        atlas_mod.cmd_refs(ns)
    # Original behavior: parens with the external. Mutation `<` would
    # skip them.
    assert "  a  (z)" in out.getvalue()


def test_refs_outgoing_row_no_parens_for_equal_content_diff_objects(monkeypatch):
    """dext and did have same content but are distinct Python objects.
    Original `!=` is False (no parens). Mutation `is not` is True
    (parens). Pin no-parens to kill IsNot."""
    import scripts.atlas as atlas_mod

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)

    # Force different objects with same content via slicing.
    src = "shared-content"
    did_str = src[:14]
    dext_str = (src + "x")[:14]  # different string object, same content
    assert did_str == dext_str and did_str is not dext_str

    class _FakeConn:
        def execute(self, q, params=None):
            if "REFERENCES" in q and "WHERE s.id" in q:
                return _FakeRS([(did_str, dext_str)])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    ns = argparse.Namespace(ident="src", direction="outgoing", func=None)
    out = io.StringIO()
    with redirect_stdout(out):
        atlas_mod.cmd_refs(ns)
    text = out.getvalue()
    # Original: dext != did is False → no parens.
    assert f"({dext_str})" not in text


# ---------------------------------------------------------------------------
# L379 same mutations on the INCOMING `sext != sid`.
# ---------------------------------------------------------------------------


def test_refs_incoming_row_parens_for_gt_alphabetic_sid(monkeypatch):
    """sext > sid lexicographically: original `sext != sid` True (parens).
    Mutation `sext > sid` would still be True (same direction) — but
    mutation `sext != sid` → `sext < sid` would be False. Kill the Lt/Gt
    swaps with strings that distinguish."""
    import scripts.atlas as atlas_mod

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)

    class _FakeConn:
        def execute(self, q, params=None):
            if "REFERENCES" in q and "WHERE d.id" in q:
                # sid="a", sext="z" → z > a.
                return _FakeRS([("a", "z")])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    ns = argparse.Namespace(ident="target", direction="incoming", func=None)
    out = io.StringIO()
    with redirect_stdout(out):
        atlas_mod.cmd_refs(ns)
    # Original behavior: parens.
    assert "  a  (z)" in out.getvalue()


def test_refs_incoming_row_no_parens_for_equal_content_diff_objects(monkeypatch):
    """Same as outgoing IsNot kill, but for the incoming row path."""
    import scripts.atlas as atlas_mod

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)

    src = "incoming-content"
    sid_str = src[:15]
    sext_str = (src + "y")[:15]
    assert sid_str == sext_str and sid_str is not sext_str

    class _FakeConn:
        def execute(self, q, params=None):
            if "REFERENCES" in q and "WHERE d.id" in q:
                return _FakeRS([(sid_str, sext_str)])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    ns = argparse.Namespace(ident="target", direction="incoming", func=None)
    out = io.StringIO()
    with redirect_stdout(out):
        atlas_mod.cmd_refs(ns)
    assert f"({sext_str})" not in out.getvalue()
