"""
cmd_dump branch coverage via subprocess.run mock.

Each of the 4 staged lake/python invocations (build, dumpdecls,
dumpimports, dumptactics, ingest) has its own `if rc != 0: return rc`
guard. A real-pipeline integration test (test_cmd_dump.py) covers
the happy path; these tests substitute a mock subprocess.run so
every failure branch is hit cheaply and the precise command + cwd
+ env shape gets pinned.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


# Build a minimal argparse.Namespace mirroring what `atlas dump
# --target=<X>` produces, with optional --no-tactics flag.
def _dump_ns(target: str | None = "Mereology", no_tactics: bool = True) -> argparse.Namespace:
    return argparse.Namespace(
        target=target, sha=None, watch=False, no_tactics=no_tactics, func=None
    )


@pytest.fixture
def mock_subprocess(monkeypatch):
    """Replace `subprocess.run` inside scripts/atlas.py with a fake
    that returns rc=0 unless told otherwise. Returns a list that
    accumulates each call's `(cmd, kwargs)` for assertion.
    """
    import scripts.atlas as atlas_mod

    calls: list[tuple] = []
    behaviors: dict[int, int] = {}  # call-index → rc to return

    def fake_run(cmd, **kwargs):
        i = len(calls)
        calls.append((cmd, kwargs))
        rc = behaviors.get(i, 0)
        return SimpleNamespace(returncode=rc)

    monkeypatch.setattr(atlas_mod.subprocess, "run", fake_run)
    return SimpleNamespace(calls=calls, behaviors=behaviors)


@pytest.fixture
def dump_env(monkeypatch, tmp_path):
    """Set up environment for cmd_dump in-process: a tmpdir blueprint
    and no leftover env vars. Returns the tmpdir Path."""
    monkeypatch.setenv("ATLAS_BLUEPRINT_DIR", str(tmp_path))
    monkeypatch.delenv("ATLAS_TARGET_MODULE", raising=False)
    return tmp_path


# ---------------------------------------------------------------------------
# Target resolution — `args.target or env or DEFAULT_TARGET`.
# ---------------------------------------------------------------------------


def test_dump_no_target_no_env_returns_two(mock_subprocess, dump_env):
    """No --target flag, no env var → exit 2 (no_target branch)."""
    import scripts.atlas as atlas_mod
    rc = atlas_mod.cmd_dump(_dump_ns(target=None))
    assert rc == 2
    # subprocess never reached.
    assert mock_subprocess.calls == []


def test_dump_target_from_env_var(mock_subprocess, dump_env, monkeypatch):
    """`ATLAS_TARGET_MODULE` env var used when --target not given."""
    monkeypatch.setenv("ATLAS_TARGET_MODULE", "EnvTarget")
    import scripts.atlas as atlas_mod
    rc = atlas_mod.cmd_dump(_dump_ns(target=None))
    assert rc == 0
    # Subprocess was called — the env target reached the pipeline.
    cmds = [c[0] for c in mock_subprocess.calls]
    assert ["lake", "build"] in cmds
    assert ["lake", "exe", "dumpdecls", "EnvTarget"] in cmds


def test_dump_target_flag_wins_over_env(mock_subprocess, dump_env, monkeypatch):
    """`--target` flag wins over env var."""
    monkeypatch.setenv("ATLAS_TARGET_MODULE", "EnvTarget")
    import scripts.atlas as atlas_mod
    atlas_mod.cmd_dump(_dump_ns(target="FlagTarget"))
    cmds = [c[0] for c in mock_subprocess.calls]
    assert ["lake", "exe", "dumpdecls", "FlagTarget"] in cmds
    # EnvTarget must not appear anywhere.
    for c in cmds:
        assert "EnvTarget" not in c


# ---------------------------------------------------------------------------
# Pipeline sequencing — each stage runs in order, propagates rc on failure.
# ---------------------------------------------------------------------------


def test_dump_invokes_four_stages_no_tactics(mock_subprocess, dump_env):
    """--no-tactics: lake build, dumpdecls, dumpimports, ingest (4 calls)."""
    import scripts.atlas as atlas_mod
    rc = atlas_mod.cmd_dump(_dump_ns(no_tactics=True))
    assert rc == 0
    cmds = [c[0] for c in mock_subprocess.calls]
    assert len(cmds) == 4
    assert cmds[0] == ["lake", "build"]
    assert cmds[1] == ["lake", "exe", "dumpdecls", "Mereology"]
    assert cmds[2] == ["lake", "exe", "dumpimports", "Mereology"]
    # Stage 4 is ingest — Python interpreter + ingest.py path.
    assert "ingest.py" in cmds[3][-1]


def test_dump_invokes_five_stages_with_tactics(mock_subprocess, dump_env):
    """Without --no-tactics: lake build, dumpdecls, dumpimports,
    dumptactics, ingest (5 calls)."""
    import scripts.atlas as atlas_mod
    rc = atlas_mod.cmd_dump(_dump_ns(no_tactics=False))
    assert rc == 0
    cmds = [c[0] for c in mock_subprocess.calls]
    assert len(cmds) == 5
    assert cmds[3] == ["lake", "exe", "dumptactics"]


def test_dump_lake_build_failure_returns_rc(mock_subprocess, dump_env):
    """If lake build fails (rc=7), cmd_dump returns 7 and skips
    later stages."""
    mock_subprocess.behaviors[0] = 7
    import scripts.atlas as atlas_mod
    rc = atlas_mod.cmd_dump(_dump_ns())
    assert rc == 7
    # Only the first stage ran.
    assert len(mock_subprocess.calls) == 1


def test_dump_dumpdecls_failure_returns_rc(mock_subprocess, dump_env):
    """dumpdecls failure (rc=3) → return 3, skip later stages."""
    mock_subprocess.behaviors[1] = 3
    import scripts.atlas as atlas_mod
    rc = atlas_mod.cmd_dump(_dump_ns())
    assert rc == 3
    assert len(mock_subprocess.calls) == 2


def test_dump_dumpimports_failure_returns_rc(mock_subprocess, dump_env):
    """dumpimports failure → return rc, skip later."""
    mock_subprocess.behaviors[2] = 5
    import scripts.atlas as atlas_mod
    rc = atlas_mod.cmd_dump(_dump_ns())
    assert rc == 5
    assert len(mock_subprocess.calls) == 3


def test_dump_dumptactics_failure_returns_rc(mock_subprocess, dump_env):
    """dumptactics failure when --no-tactics is off → return rc."""
    mock_subprocess.behaviors[3] = 9
    import scripts.atlas as atlas_mod
    rc = atlas_mod.cmd_dump(_dump_ns(no_tactics=False))
    assert rc == 9
    assert len(mock_subprocess.calls) == 4


def test_dump_ingest_failure_returns_rc_no_tactics(mock_subprocess, dump_env):
    """ingest failure (4th stage when --no-tactics) → return rc."""
    mock_subprocess.behaviors[3] = 11
    import scripts.atlas as atlas_mod
    rc = atlas_mod.cmd_dump(_dump_ns(no_tactics=True))
    assert rc == 11


def test_dump_ingest_failure_returns_rc_with_tactics(mock_subprocess, dump_env):
    """ingest failure (5th stage when tactics enabled) → return rc."""
    mock_subprocess.behaviors[4] = 13
    import scripts.atlas as atlas_mod
    rc = atlas_mod.cmd_dump(_dump_ns(no_tactics=False))
    assert rc == 13


# ---------------------------------------------------------------------------
# Subprocess env propagation.
# ---------------------------------------------------------------------------


def test_dump_propagates_blueprint_env(mock_subprocess, dump_env):
    """Each subprocess gets ATLAS_BLUEPRINT_DIR set to the resolved path."""
    import scripts.atlas as atlas_mod
    atlas_mod.cmd_dump(_dump_ns())
    for cmd, kwargs in mock_subprocess.calls:
        env = kwargs.get("env", {})
        assert env.get("ATLAS_BLUEPRINT_DIR") == str(dump_env)


def test_dump_propagates_target_env(mock_subprocess, dump_env):
    """Each subprocess gets ATLAS_TARGET_MODULE set to the resolved target."""
    import scripts.atlas as atlas_mod
    atlas_mod.cmd_dump(_dump_ns(target="SomeTarget"))
    for cmd, kwargs in mock_subprocess.calls:
        env = kwargs.get("env", {})
        assert env.get("ATLAS_TARGET_MODULE") == "SomeTarget"


# ---------------------------------------------------------------------------
# --no-tactics placeholder file.
# ---------------------------------------------------------------------------


def test_dump_no_tactics_writes_placeholder(mock_subprocess, dump_env):
    """--no-tactics writes `tactics.json = []` to the blueprint dir
    so ingest finds it."""
    import scripts.atlas as atlas_mod
    atlas_mod.cmd_dump(_dump_ns(no_tactics=True))
    tactics = dump_env / "tactics.json"
    assert tactics.exists()
    assert tactics.read_text().strip() == "[]"


def test_dump_with_tactics_no_placeholder(mock_subprocess, dump_env):
    """Without --no-tactics, no placeholder gets written (dumptactics
    is supposed to produce the real file)."""
    import scripts.atlas as atlas_mod
    atlas_mod.cmd_dump(_dump_ns(no_tactics=False))
    tactics = dump_env / "tactics.json"
    assert not tactics.exists()


def test_dump_no_tactics_does_not_overwrite_existing(mock_subprocess, dump_env):
    """If tactics.json already exists, --no-tactics does NOT overwrite
    it (the `if not exists: write` guard)."""
    tactics = dump_env / "tactics.json"
    tactics.write_text('[{"existing": "content"}]')
    import scripts.atlas as atlas_mod
    atlas_mod.cmd_dump(_dump_ns(no_tactics=True))
    # Content preserved.
    assert "existing" in tactics.read_text()


# ---------------------------------------------------------------------------
# Blueprint dir creation.
# ---------------------------------------------------------------------------


def test_dump_creates_blueprint_dir(mock_subprocess, monkeypatch, tmp_path):
    """cmd_dump creates the blueprint dir if it doesn't exist."""
    new_bp = tmp_path / "newly_made"
    assert not new_bp.exists()
    monkeypatch.setenv("ATLAS_BLUEPRINT_DIR", str(new_bp))
    import scripts.atlas as atlas_mod
    atlas_mod.cmd_dump(_dump_ns())
    assert new_bp.exists()
    assert new_bp.is_dir()
