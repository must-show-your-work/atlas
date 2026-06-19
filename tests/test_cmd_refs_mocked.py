"""
cmd_refs REFERENCES branch coverage via mocked kuzu connection.

The Mereology fixture has zero REFERENCES (Commentary→Commentary)
edges — the corpus only has one external `atlas commentary for Nat`
block and nothing else cross-references it. To kill the mutations
in cmd_refs's REFERENCES branches, mock `_open_db` to return a fake
conn whose `execute` returns canned data per cypher query shape.
"""

from __future__ import annotations

import argparse
import io
import sys
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace

import pytest


class _FakeResult:
    """Minimal kuzu QueryResult shim: has_next() + get_next() over a
    list of tuples."""

    def __init__(self, rows: list[tuple]):
        self._rows = list(rows)

    def has_next(self) -> bool:
        return bool(self._rows)

    def get_next(self):
        return self._rows.pop(0)

    def get_column_names(self) -> list[str]:
        return [f"c{i}" for i in range(len(self._rows[0]) if self._rows else 0)]


class _FakeConn:
    """Routes cypher queries to canned result sets keyed by a
    substring of the cypher text. Used to inject REFERENCES rows
    that Mereology doesn't naturally produce."""

    def __init__(self, routes: dict[str, list[tuple]]):
        # Map "needle" → rows. First matching needle wins.
        self.routes = routes

    def execute(self, query: str, params: dict | None = None):
        for needle, rows in self.routes.items():
            if needle in query:
                return _FakeResult(rows)
        return _FakeResult([])


@pytest.fixture
def mock_db(monkeypatch):
    """Stub `_open_db` to return `(fake_db, fake_conn)` keyed by
    the routes the test installs into `routes`. Test mutates the
    dict to add canned results per cypher needle."""
    import scripts.atlas as atlas_mod

    routes: dict[str, list[tuple]] = {}

    def fake_open():
        return (object(), _FakeConn(routes))

    monkeypatch.setattr(atlas_mod, "_open_db", fake_open)
    return routes


def _refs_ns(ident: str, direction: str = "outgoing") -> argparse.Namespace:
    return argparse.Namespace(ident=ident, direction=direction, func=None)


def _capture(call):
    """Run a callable, return (rc, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = call()
    return rc, out.getvalue(), err.getvalue()


# ---------------------------------------------------------------------------
# REFERENCES outgoing — surfaces when target's Commentary has outgoing
# REFERENCES rows.
# ---------------------------------------------------------------------------


def test_refs_outgoing_references_emits_section_header(mock_db):
    """Mock REFERENCES outgoing rows; assert the `=== X → (outgoing
    REFERENCES) ===` header prints."""
    mock_db["REFERENCES]->(d:Commentary) WHERE s.id"] = [
        ("dst-id", "dst-external"),
    ]
    import scripts.atlas as atlas_mod
    rc, out, err = _capture(lambda: atlas_mod.cmd_refs(_refs_ns("src-id")))
    assert rc == 0
    assert "=== src-id → (outgoing REFERENCES) ===" in out


def test_refs_outgoing_references_emits_row_with_external(mock_db):
    """Row format: `  <id>  (<external_target>)` when external differs."""
    mock_db["REFERENCES]->(d:Commentary) WHERE s.id"] = [
        ("commentary-id", "Equiv.Perm"),
    ]
    import scripts.atlas as atlas_mod
    rc, out, err = _capture(lambda: atlas_mod.cmd_refs(_refs_ns("src-id")))
    # Row format: 2-space indent + id + double-space + (external).
    assert "  commentary-id  (Equiv.Perm)" in out


def test_refs_outgoing_references_omits_external_when_same(mock_db):
    """When external_target matches the id, the parenthesized
    redundancy is suppressed (the `if dext and dext != did` guard)."""
    mock_db["REFERENCES]->(d:Commentary) WHERE s.id"] = [
        ("Equiv.Perm", "Equiv.Perm"),
    ]
    import scripts.atlas as atlas_mod
    rc, out, err = _capture(lambda: atlas_mod.cmd_refs(_refs_ns("src-id")))
    assert "  Equiv.Perm" in out
    assert "(Equiv.Perm)" not in out


def test_refs_outgoing_references_omits_external_when_none(mock_db):
    """When external_target is empty/None, parens suppressed."""
    mock_db["REFERENCES]->(d:Commentary) WHERE s.id"] = [
        ("internal-id", ""),
    ]
    import scripts.atlas as atlas_mod
    rc, out, err = _capture(lambda: atlas_mod.cmd_refs(_refs_ns("src-id")))
    assert "  internal-id\n" in out
    assert "()" not in out


# ---------------------------------------------------------------------------
# REFERENCES incoming.
# ---------------------------------------------------------------------------


def test_refs_incoming_references_emits_header(mock_db):
    """`← (incoming REFERENCES) ===` header on incoming branch."""
    mock_db["REFERENCES]->(d:Commentary) WHERE d.id"] = [
        ("incoming-src", "incoming-src-ext"),
    ]
    import scripts.atlas as atlas_mod
    rc, out, err = _capture(
        lambda: atlas_mod.cmd_refs(_refs_ns("target", direction="incoming"))
    )
    assert "=== target ← (incoming REFERENCES) ===" in out


def test_refs_incoming_references_row(mock_db):
    """Incoming row format: `  <id>  (<external>)`."""
    mock_db["REFERENCES]->(d:Commentary) WHERE d.id"] = [
        ("src-cmtr", "src-ext"),
    ]
    import scripts.atlas as atlas_mod
    rc, out, err = _capture(
        lambda: atlas_mod.cmd_refs(_refs_ns("target", direction="incoming"))
    )
    assert "  src-cmtr  (src-ext)" in out


# ---------------------------------------------------------------------------
# Both directions — assert both headers + rows present.
# ---------------------------------------------------------------------------


def test_refs_both_directions_surface_both_branches(mock_db):
    """With `--both`, both REFERENCES branches fire if both have rows."""
    mock_db["REFERENCES]->(d:Commentary) WHERE s.id"] = [("out-id", "")]
    mock_db["REFERENCES]->(d:Commentary) WHERE d.id"] = [("in-id", "")]
    import scripts.atlas as atlas_mod
    rc, out, err = _capture(
        lambda: atlas_mod.cmd_refs(_refs_ns("target", direction="both"))
    )
    assert "=== target → (outgoing REFERENCES) ===" in out
    assert "=== target ← (incoming REFERENCES) ===" in out


# ---------------------------------------------------------------------------
# USES branches via mock (also covered by real-data tests, but
# replicated here to keep cmd_refs's USES-branch coverage stable
# even if Mereology shape ever changes).
# ---------------------------------------------------------------------------


def test_refs_outgoing_uses_section_header(mock_db):
    """`→ (outgoing USES, Decl→Decl) ===` header."""
    mock_db["MATCH (s:Decl {name: $id})-[:USES]"] = [("dst-decl",)]
    import scripts.atlas as atlas_mod
    rc, out, err = _capture(lambda: atlas_mod.cmd_refs(_refs_ns("the-name")))
    assert "=== the-name → (outgoing USES, Decl→Decl) ===" in out
    assert "  dst-decl" in out


def test_refs_incoming_uses_section_header(mock_db):
    """`← (incoming USES, Decl→Decl) ===` header."""
    mock_db["MATCH (s:Decl)-[:USES]->(d:Decl {name: $id})"] = [("src-decl",)]
    import scripts.atlas as atlas_mod
    rc, out, err = _capture(
        lambda: atlas_mod.cmd_refs(_refs_ns("name", direction="incoming"))
    )
    assert "=== name ← (incoming USES, Decl→Decl) ===" in out
    assert "  src-decl" in out


# ---------------------------------------------------------------------------
# Empty result path — exit code + message.
# ---------------------------------------------------------------------------


def test_refs_empty_all_branches_exit_one(mock_db):
    """When every branch returns empty → exit 1 with guidance."""
    # No routes installed → all queries return [].
    import scripts.atlas as atlas_mod
    rc, out, err = _capture(lambda: atlas_mod.cmd_refs(_refs_ns("nothing")))
    assert rc == 1
    assert "no references found" in err
    assert "`nothing`" in err


def test_refs_empty_does_not_print_section_headers(mock_db):
    """Empty case must NOT emit any `=== ... ===` header."""
    import scripts.atlas as atlas_mod
    rc, out, err = _capture(lambda: atlas_mod.cmd_refs(_refs_ns("nothing")))
    assert "===" not in out
    assert "===" not in err


# ---------------------------------------------------------------------------
# fetch helper — RuntimeError on cypher exec is propagated as exit 1.
# ---------------------------------------------------------------------------


def test_refs_kuzu_error_returns_one(monkeypatch):
    """`fetch` catches RuntimeError, prints a `kuzu error:` message,
    and SystemExit(1). The outer `cmd_refs` doesn't catch it."""
    import scripts.atlas as atlas_mod

    class _BoomConn:
        def execute(self, *a, **kw):
            raise RuntimeError("simulated kuzu failure")

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _BoomConn()))

    err_buf = io.StringIO()
    with pytest.raises(SystemExit) as ei:
        with redirect_stderr(err_buf):
            atlas_mod.cmd_refs(_refs_ns("ident"))
    assert ei.value.code == 1
    assert "kuzu error" in err_buf.getvalue()
    assert "simulated kuzu failure" in err_buf.getvalue()
