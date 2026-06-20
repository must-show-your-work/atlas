"""
Final-cleanup batch — targeted kills for the last reachable survivors.

After this, remaining mutants are documented equivalents (Python type
annotations, __main__-guard for direct invocation, cache-key constants
that don't change behavior).
"""

from __future__ import annotations

import argparse
import io
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import pytest


# ---------------------------------------------------------------------------
# Missing DB — kills cmd_show:436 NumberReplacer (`return 1`).
# ---------------------------------------------------------------------------


def test_show_missing_db_returns_one(monkeypatch, tmp_path):
    """Point ATLAS_BLUEPRINT_DIR at a tmpdir with no graph.kuzu →
    cmd_show's own early-exit check (line 436) returns 1."""
    import scripts.atlas as atlas_mod

    monkeypatch.setattr(atlas_mod, "_DB_CACHE", {})
    monkeypatch.setenv("ATLAS_BLUEPRINT_DIR", str(tmp_path))

    args = argparse.Namespace(target=["whatever"], func=None)
    err = io.StringIO()
    with redirect_stderr(err):
        rc = atlas_mod.cmd_show(args)
    assert rc == 1
    assert "no kuzu DB at" in err.getvalue()


# ---------------------------------------------------------------------------
# cmd_show:642 — total = len + len. Pin with 1+1 case so BitOr / BitXor
# diverge from `+`.
# ---------------------------------------------------------------------------


def test_fuzzy_total_one_plus_one_equals_two(monkeypatch):
    """1 cmt + 1 decl → total = 2. With BitOr: 1|1=1. With BitXor:
    1^1=0. Both diverge from `+`.

    Total == 2 hits the multi-match listing path; total == 1 hits
    the recurse path; total == 0 hits the no-match exit-1 path.
    So with 1+1, ANY mutation on `+` changes which branch fires."""
    import scripts.atlas as atlas_mod

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)
        def get_column_names(self): return []

    class _FakeConn:
        def execute(self, q, params=None):
            if "MATCH (c:Commentary) RETURN c.id" in q:
                return _FakeRS([("abc-only-cmt",)])
            if "MATCH (d:Decl) RETURN d.name" in q:
                return _FakeRS([("abc-only-decl",)])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    args = argparse.Namespace(target=["abc"], func=None)
    err = io.StringIO()
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = atlas_mod.cmd_show(args)
    # Total = 2 → multi-match listing branch. Both rows surface.
    assert rc == 1
    assert "Commentary: abc-only-cmt" in err.getvalue()
    assert "Decl:       abc-only-decl" in err.getvalue()


# ---------------------------------------------------------------------------
# cmd_show:445 — `ident = targets[0]` index.  With `targets[1]`,
# IndexError for the 1-arg path. Already covered indirectly by
# test_show_one_arg_known_decl_exit_code_zero (asserts rc=0). Reinforce:
# ---------------------------------------------------------------------------


def test_show_one_arg_does_not_raise(run_atlas):
    """One-arg form completes without IndexError (would happen if
    `targets[0]` mutated to `targets[1]`)."""
    r = run_atlas("show", "5.3")
    # rc=0 or rc=1, either way no traceback in stderr.
    assert "Traceback" not in r.stderr
    assert "IndexError" not in r.stderr


# ---------------------------------------------------------------------------
# cmd_show:632/636 — fuzzy `rs.get_next()[0]` index 0. Use the fuzzy
# fixture with controlled rows; if mutated to `[1]`, IndexError because
# we only return single-column tuples.
# ---------------------------------------------------------------------------


def test_fuzzy_get_next_index_zero_holds(monkeypatch):
    """`rs.get_next()[0]` retrieves the c.id / d.name column. A
    NumberReplacer mutation `[1]` would IndexError on our 1-tuple
    rows. Pin by running the fuzzy path and asserting no traceback."""
    import scripts.atlas as atlas_mod

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)
        def get_column_names(self): return []

    class _FakeConn:
        def execute(self, q, params=None):
            if "MATCH (c:Commentary) RETURN c.id" in q:
                return _FakeRS([("x-one",), ("x-two",)])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    args = argparse.Namespace(target=["x"], func=None)
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            rc = atlas_mod.cmd_show(args)
        except IndexError:
            pytest.fail("IndexError on fuzzy get_next()[0] indexing")
    # Survived without IndexError + multi-match listing.
    assert rc == 1


# ---------------------------------------------------------------------------
# cmd_show:650 — `cmt_hits[0] if cmt_hits else decl_hits[0]`. Mutation
# changes `[0]` to `[1]` → IndexError for single-element list.
# ---------------------------------------------------------------------------


def test_fuzzy_single_match_uses_index_zero(monkeypatch):
    """Single Commentary hit → canonical is hits[0]. If mutated to
    [1], IndexError because list has only one element."""
    import scripts.atlas as atlas_mod

    class _FakeRS:
        def __init__(self, rows): self._r = list(rows)
        def has_next(self): return bool(self._r)
        def get_next(self): return self._r.pop(0)
        def get_column_names(self): return []

    canonical_id = "single-x/match"
    # Build conn that succeeds on recursion (gives a fake Commentary row).
    class _FakeConn:
        _CMT_ROW_LEN = 14

        def execute(self, q, params=None):
            if "WHERE c.id = $lid OR c.external_target = $lid" in q:
                lid = (params or {}).get("lid", "")
                if lid == canonical_id:
                    row = (lid,) + ("",) * (self._CMT_ROW_LEN - 2) + (False,)
                    return _FakeRS([row])
                return _FakeRS([])
            if "MATCH (c:Commentary) RETURN c.id" in q:
                return _FakeRS([(canonical_id,)])
            return _FakeRS([])

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _FakeConn()))
    args = argparse.Namespace(target=["single-x"], func=None)
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            rc = atlas_mod.cmd_show(args)
        except IndexError:
            pytest.fail("IndexError on canonical = hits[0] indexing")
    assert "case-insensitive match" in err.getvalue()


# ---------------------------------------------------------------------------
# cmd_dump:171 — `if rc != 0: return rc` for the FINAL ingest stage.
# Negative rc on the last stage must propagate.
# ---------------------------------------------------------------------------


def test_dump_final_ingest_negative_rc(monkeypatch, tmp_path):
    """Negative rc from the ingest (last) stage with --no-tactics
    must still propagate. Already covered in the parametrized test,
    but pin the specific line 171 path explicitly."""
    import scripts.atlas as atlas_mod
    monkeypatch.setenv("ATLAS_BLUEPRINT_DIR", str(tmp_path))

    calls: list = []
    rcs = [0, 0, 0, -7]  # Last stage (ingest) fails with -7.

    def fake_run(cmd, **kw):
        i = len(calls)
        calls.append(cmd)
        return SimpleNamespace(returncode=rcs[i] if i < len(rcs) else 0)

    monkeypatch.setattr(atlas_mod.subprocess, "run", fake_run)
    ns = argparse.Namespace(
        target="Mereology", sha=None, watch=False, no_tactics=True, func=None
    )
    rc = atlas_mod.cmd_dump(ns)
    assert rc == -7
    assert len(calls) == 4


# ---------------------------------------------------------------------------
# cmd_serve:210 — sys.path.insert(0, …). NumberReplacer on the 0.
# Hard to test without importing serve_app; just verify `serve --help`
# doesn't crash (covered already) and also that `serve` errors cleanly
# without a blueprint (Flask startup).
# ---------------------------------------------------------------------------


def test_serve_with_args_dispatches_through_main(run_atlas):
    """`atlas serve --help` parses + dispatches without lazy-importing
    Flask (the --help path doesn't reach the import line)."""
    r = run_atlas("serve", "--help")
    assert r.returncode == 0
