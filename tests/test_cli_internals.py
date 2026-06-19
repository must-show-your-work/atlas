"""
Internals coverage — `_open_db`, `_print_query_results`, `cmd_query`
file-loading path, `cmd_q` error paths, `main` entry-point, `fetch`
exception handling.

These small helpers each carry a few branches that the high-level
tests don't reach directly. Most are tested via in-process import +
monkeypatch on the dependencies.
"""

from __future__ import annotations

import argparse
import io
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import pytest


# ---------------------------------------------------------------------------
# _open_db — read_only mode + cache key.
# ---------------------------------------------------------------------------


def test_open_db_caches_per_path(monkeypatch, tmp_path):
    """Two calls with the same path return the same Database object —
    the `_DB_CACHE` keyed-by-(path, read_only) cache hit."""
    import scripts.atlas as atlas_mod

    db_path = tmp_path / "graph.kuzu"
    db_path.write_bytes(b"dummy")

    class _FakeDB:
        def __init__(self, path, **kw):
            self.path = path
            self.kwargs = kw

    class _FakeConn:
        def __init__(self, db):
            self.db = db

    monkeypatch.setattr(atlas_mod, "_DB_CACHE", {})
    monkeypatch.setattr(atlas_mod.os, "environ", {"ATLAS_BLUEPRINT_DIR": str(tmp_path)})
    # Patch kuzu inside _open_db (lazy import).
    import sys as _sys
    fake_kuzu = SimpleNamespace(Database=_FakeDB, Connection=_FakeConn)
    monkeypatch.setitem(_sys.modules, "kuzu", fake_kuzu)

    db1, conn1 = atlas_mod._open_db()
    db2, conn2 = atlas_mod._open_db()
    assert db1 is db2
    assert conn1 is conn2


def test_open_db_uses_read_only(monkeypatch, tmp_path):
    """`_open_db` opens kuzu.Database with `read_only=True`."""
    import scripts.atlas as atlas_mod

    db_path = tmp_path / "graph.kuzu"
    db_path.write_bytes(b"dummy")

    opens: list[dict] = []

    class _FakeDB:
        def __init__(self, path, **kw):
            opens.append(kw)

    class _FakeConn:
        def __init__(self, db):
            pass

    monkeypatch.setattr(atlas_mod, "_DB_CACHE", {})
    monkeypatch.setattr(atlas_mod.os, "environ", {"ATLAS_BLUEPRINT_DIR": str(tmp_path)})
    import sys as _sys
    monkeypatch.setitem(_sys.modules, "kuzu",
                        SimpleNamespace(Database=_FakeDB, Connection=_FakeConn))

    atlas_mod._open_db()
    assert opens[0].get("read_only") is True


def test_open_db_missing_exits_one(monkeypatch, tmp_path):
    """Missing graph.kuzu → exit code 1 (sys.exit(1))."""
    import scripts.atlas as atlas_mod

    monkeypatch.setattr(atlas_mod, "_DB_CACHE", {})
    monkeypatch.setattr(atlas_mod.os, "environ", {"ATLAS_BLUEPRINT_DIR": str(tmp_path)})

    err_buf = io.StringIO()
    with pytest.raises(SystemExit) as ei:
        with redirect_stderr(err_buf):
            atlas_mod._open_db()
    assert ei.value.code == 1
    assert "no kuzu DB" in err_buf.getvalue()


# ---------------------------------------------------------------------------
# _print_query_results — header + row format.
# ---------------------------------------------------------------------------


def test_print_query_results_returns_zero_for_empty():
    """No rows → return value 0 (counter starts at 0)."""
    import scripts.atlas as atlas_mod

    class _RS:
        def get_column_names(self): return ["a"]
        def has_next(self): return False
        def get_next(self): raise RuntimeError("shouldn't")

    n = atlas_mod._print_query_results(_RS())
    assert n == 0


def test_print_query_results_counts_each_row():
    """Each iteration increments the count by 1 — `n += 1`."""
    import scripts.atlas as atlas_mod

    rows = [("a",), ("b",), ("c",)]

    class _RS:
        def __init__(self, r):
            self.r = list(r)
        def get_column_names(self): return ["col"]
        def has_next(self): return bool(self.r)
        def get_next(self): return self.r.pop(0)

    n = atlas_mod._print_query_results(_RS(rows))
    assert n == 3


def test_print_query_results_emits_header():
    """First line of output is the column names joined."""
    import scripts.atlas as atlas_mod

    class _RS:
        def get_column_names(self): return ["alpha", "beta"]
        def has_next(self): return False
        def get_next(self): raise RuntimeError

    buf = io.StringIO()
    with redirect_stdout(buf):
        atlas_mod._print_query_results(_RS())
    assert "alpha" in buf.getvalue().split("\n")[0]
    assert "beta" in buf.getvalue().split("\n")[0]


def test_print_query_results_emits_dashes():
    """Second line is dashes — at least 4 dashes per column (min width)."""
    import scripts.atlas as atlas_mod

    class _RS:
        def get_column_names(self): return ["x"]
        def has_next(self): return False
        def get_next(self): raise RuntimeError

    buf = io.StringIO()
    with redirect_stdout(buf):
        atlas_mod._print_query_results(_RS())
    lines = buf.getvalue().split("\n")
    # Header `x`, separator `----` (min width 4 even when col name is 1 char).
    assert lines[1] == "----"


# ---------------------------------------------------------------------------
# cmd_query — file-loading + error paths.
# ---------------------------------------------------------------------------


def test_query_from_file_atsign(call_atlas, tmp_path, monkeypatch):
    """`@<file>` reads the cypher from the file."""
    cypher_file = tmp_path / "q.cypher"
    cypher_file.write_text("MATCH (d:Decl) RETURN count(d) AS n")
    r = call_atlas("query", f"@{cypher_file}")
    assert r.returncode == 0
    assert "38" in r.stdout


def test_query_at_missing_file_returns_one(call_atlas):
    """`@<missing-file>` → exit 1 with file-not-found message."""
    r = call_atlas("query", "@/nonexistent/path/q.cypher")
    assert r.returncode == 1
    assert "file not found" in r.stderr


# ---------------------------------------------------------------------------
# cmd_q — error message format.
# ---------------------------------------------------------------------------


def test_q_unknown_name_message_format(call_atlas):
    """Unknown bundled query name → error includes both name and the
    looked-at path."""
    r = call_atlas("q", "no_such")
    assert r.returncode == 1
    err = r.stderr
    assert "no bundled query named `no_such`" in err
    assert "looked at" in err
    assert "no_such.cypher" in err


def test_q_kuzu_runtime_error_returns_one(tmp_path, monkeypatch):
    """When the bundled query's cypher throws RuntimeError in kuzu,
    cmd_q catches it, prints `kuzu error: <msg>`, and returns 1."""
    import scripts.atlas as atlas_mod

    # Build a fake ATLAS_ROOT with a queries dir + one cypher file.
    fake_root = tmp_path
    queries_dir = fake_root / "scripts" / "queries"
    queries_dir.mkdir(parents=True)
    (queries_dir / "boom.cypher").write_text("RETURN 1")
    monkeypatch.setattr(atlas_mod, "ATLAS_ROOT", fake_root)

    class _BoomConn:
        def execute(self, *a): raise RuntimeError("simulated boom")

    monkeypatch.setattr(atlas_mod, "_open_db", lambda: (object(), _BoomConn()))

    import argparse
    ns = argparse.Namespace(name="boom", list=False, func=None)
    captured = io.StringIO()
    with redirect_stderr(captured):
        rc = atlas_mod.cmd_q(ns)
    assert rc == 1
    assert "kuzu error" in captured.getvalue()
    assert "simulated boom" in captured.getvalue()


# ---------------------------------------------------------------------------
# main entry point — argv handling.
# ---------------------------------------------------------------------------


def test_main_with_argv_runs_show(call_atlas):
    """main(argv) is what `call_atlas` uses; verify a fresh main()
    call with explicit argv parses and dispatches correctly."""
    import scripts.atlas as atlas_mod

    buf_out = io.StringIO()
    buf_err = io.StringIO()
    with redirect_stdout(buf_out), redirect_stderr(buf_err):
        try:
            rc = atlas_mod.main(["show", "axiom", "1.1"])
        except SystemExit as e:
            rc = e.code or 0
    assert rc == 0
    assert "Commentary: axiom/1.1" in buf_out.getvalue()
