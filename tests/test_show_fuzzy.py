"""
Mock-conn coverage for `cmd_show`'s fuzzy-match fallback.

Exact-match paths use the live fixture (test_show.py / test_show_deep.py).
The fuzzy path (`total = len(cmt_hits) + len(decl_hits)`, exit codes
1/0, `cmt_hits[0]` index, single-match recursion vs multi-match
listing) needs controlled Commentary/Decl id sets — easiest via a
fake conn.
"""

from __future__ import annotations

import argparse
import io
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace

import pytest


class _FakeRS:
    def __init__(self, rows): self._r = list(rows)
    def has_next(self): return bool(self._r)
    def get_next(self): return self._r.pop(0)
    def get_column_names(self): return []


class _FakeConn:
    """Routes cypher queries by needle to canned result sets.

    For the fuzzy-recurse path (`total == 1` → cmd_show(args)
    recurses with the canonical id), the second call's exact-match
    Commentary query needs to succeed; otherwise we'd infinite-loop.
    Treat any canonical-id Commentary lookup as a hit with a
    minimal-but-valid row tuple.
    """

    # Fields the Commentary SELECT returns, in order:
    # id, target_kind, target_num, external_target, decl,
    # page, page_end, display_name, preface, notes, tags,
    # aliases, alias_refs, suppressed.
    _CMT_ROW_LEN = 14

    def __init__(self, exact: dict, all_cmts: list, all_decls: list):
        self.exact = exact
        self.all_cmts = all_cmts
        self.all_decls = all_decls

    def execute(self, q, params=None):
        if "WHERE c.id = $lid OR c.external_target = $lid" in q:
            # On recursion: if the lookup id matches any of our
            # all_cmts list (case-insensitive), return a fake row to
            # terminate the recursion.
            lid = (params or {}).get("lid", "")
            if any(lid.lower() == c.lower() for c in self.all_cmts):
                row = (lid,) + ("",) * (self._CMT_ROW_LEN - 2) + (False,)
                return _FakeRS([row])
            return _FakeRS(self.exact.get("commentary", []))
        if "MATCH (x:Complex {name: $name})" in q and "level" in q.lower():
            return _FakeRS(self.exact.get("complex", []))
        if "MATCH (d:Decl {name: $name})" in q:
            # On recursion: if the lookup name is one of the all_decls,
            # return a minimal Decl row to terminate.
            name = (params or {}).get("name", "")
            if name in self.all_decls:
                # Decl SELECT returns 21 columns (see cmd_show).
                row = (name,) + ("",) * 11 + (None,) * 4 + (0, "", "", 0, "")
                return _FakeRS([row])
            return _FakeRS(self.exact.get("decl", []))
        # Fuzzy fallback: enumerate all Commentary ids + Decl names.
        if "MATCH (c:Commentary) RETURN c.id" in q:
            return _FakeRS([(i,) for i in self.all_cmts])
        if "MATCH (d:Decl) RETURN d.name" in q:
            return _FakeRS([(n,) for n in self.all_decls])
        return _FakeRS([])


def _run_show(monkeypatch, target_arg, **conn_kw):
    import scripts.atlas as atlas_mod
    conn = _FakeConn(exact={}, **conn_kw)
    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), conn))

    targets = target_arg if isinstance(target_arg, list) else [target_arg]
    args = argparse.Namespace(target=targets, func=None)
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = atlas_mod.cmd_show(args)
    return rc, out.getvalue(), err.getvalue()


# ---------------------------------------------------------------------------
# total = len(cmt_hits) + len(decl_hits) — kills Add → Sub etc.
# ---------------------------------------------------------------------------


def test_fuzzy_total_counts_both_lists(monkeypatch):
    """When both lists have matches, total = sum. With multi-match
    output, both kinds of rows appear.
    """
    rc, out, err = _run_show(
        monkeypatch,
        "abc",
        all_cmts=["abc-cmt-1", "abc-cmt-2"],
        all_decls=["abc-decl-1"],
    )
    # 2 Commentary + 1 Decl = 3 matches → multi-match listing path.
    assert rc == 1
    assert "Commentary: abc-cmt-1" in err
    assert "Commentary: abc-cmt-2" in err
    assert "Decl:       abc-decl-1" in err


def test_fuzzy_zero_matches_exits_one_with_no_listing(monkeypatch):
    """total == 0 → exit 1 with "no Commentary or Decl found" message
    and NO listing."""
    rc, out, err = _run_show(
        monkeypatch,
        "nothing-here",
        all_cmts=["foo", "bar"],
        all_decls=["baz"],
    )
    assert rc == 1
    assert "no Commentary or Decl found for `nothing-here`" in err
    # No `did you mean:` listing.
    assert "did you mean:" not in err


def test_fuzzy_one_match_recurses(monkeypatch):
    """Exactly one substring match → fall-through message + recursion.

    Build a corpus where `unique-key` matches exactly one Commentary id.
    The recursion exact-match still finds nothing (our fake conn
    returns no exact rows), so we end up at the multi-match path with
    1 result OR get the fall-through message.
    """
    rc, out, err = _run_show(
        monkeypatch,
        "unique-key",
        all_cmts=["unique-key/full"],
        all_decls=["something-else"],
    )
    # The fall-through banner must mention the canonical id.
    assert "no exact match for `unique-key`" in err
    assert "case-insensitive match" in err
    assert "unique-key/full" in err


# ---------------------------------------------------------------------------
# Listing format — `  Commentary: ` 2-space indent, `  Decl:       `
# right-padded.
# ---------------------------------------------------------------------------


def test_fuzzy_listing_commentary_prefix(monkeypatch):
    """Commentary rows prefix: `  Commentary: <id>`."""
    rc, out, err = _run_show(
        monkeypatch,
        "abc",
        all_cmts=["abc/x", "abc/y"],
        all_decls=[],
    )
    assert rc == 1
    assert "  Commentary: abc/x" in err
    assert "  Commentary: abc/y" in err


def test_fuzzy_listing_decl_prefix(monkeypatch):
    """Decl rows prefix: `  Decl:       <name>` (5-space pad after colon)."""
    rc, out, err = _run_show(
        monkeypatch,
        "abc",
        all_cmts=[],
        all_decls=["abc-decl-x", "abc-decl-y"],
    )
    assert rc == 1
    assert "  Decl:       abc-decl-x" in err
    assert "  Decl:       abc-decl-y" in err


# ---------------------------------------------------------------------------
# `for h in cmt_hits` / `for h in decl_hits` — ZeroIterationForLoop
# mutation suppresses the listing.
# ---------------------------------------------------------------------------


def test_fuzzy_for_loop_emits_all_rows(monkeypatch):
    """With 3 Commentary hits, all 3 rows appear. A
    ZeroIterationForLoop mutation would emit zero, but the test for
    multi-row counts would fail."""
    rc, out, err = _run_show(
        monkeypatch,
        "abc",
        all_cmts=["abc/1", "abc/2", "abc/3"],
        all_decls=[],
    )
    assert rc == 1
    rows = [l for l in err.splitlines() if "  Commentary: " in l]
    assert len(rows) == 3, f"expected 3 listing rows, got {len(rows)}: {rows}"


# ---------------------------------------------------------------------------
# Single match — `canonical = cmt_hits[0] if cmt_hits else decl_hits[0]`.
# ---------------------------------------------------------------------------


def test_fuzzy_single_cmt_match_canonical_picks_cmt(monkeypatch):
    """When only one Commentary id matches, that's the canonical."""
    rc, out, err = _run_show(
        monkeypatch,
        "only-cmt",
        all_cmts=["only-cmt/exact"],
        all_decls=[],
    )
    assert "case-insensitive match `only-cmt/exact`" in err


def test_fuzzy_single_decl_match_canonical_picks_decl(monkeypatch):
    """When only one Decl name matches (and no Commentary), that's
    the canonical."""
    rc, out, err = _run_show(
        monkeypatch,
        "only-decl",
        all_cmts=[],
        all_decls=["only-decl-real"],
    )
    assert "case-insensitive match `only-decl-real`" in err
