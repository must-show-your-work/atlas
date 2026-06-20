"""
Targeted kills for the remaining survivors after the first 5 rounds:
  - cmd_dump per-stage negative rc handling (`if rc != 0` survives
    against negative rcs)
  - cmd_dump `bp.mkdir(parents=True, exist_ok=True)` flags
  - cmd_q queries-dir-missing branch (need monkeypatch)
  - cmd_refs REFERENCES direction guards
  - build_parser db_sub required=True
  - cmd_show :650 `cmt_hits[0] if cmt_hits else decl_hits[0]` swap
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
# cmd_dump — per-stage negative rc propagation.
# ---------------------------------------------------------------------------


@pytest.fixture
def dump_calls(monkeypatch, tmp_path):
    """Set up cmd_dump with a recording fake subprocess.run.
    Returns (calls, behaviors) — populate behaviors[i] = rc to control
    the i-th subprocess.run's return code."""
    import scripts.atlas as atlas_mod
    monkeypatch.setenv("ATLAS_BLUEPRINT_DIR", str(tmp_path))
    monkeypatch.delenv("ATLAS_TARGET_MODULE", raising=False)

    calls: list = []
    behaviors: dict[int, int] = {}

    def fake_run(cmd, **kw):
        i = len(calls)
        calls.append(cmd)
        return SimpleNamespace(returncode=behaviors.get(i, 0))

    monkeypatch.setattr(atlas_mod.subprocess, "run", fake_run)
    return SimpleNamespace(calls=calls, behaviors=behaviors, tmp=tmp_path)


def _dump_ns(no_tactics: bool = True) -> argparse.Namespace:
    return argparse.Namespace(
        target="Mereology", sha=None, watch=False, no_tactics=no_tactics, func=None
    )


@pytest.mark.parametrize("stage_idx,stage_name,no_tactics", [
    (0, "lake build", True),
    (1, "dumpdecls", True),
    (2, "dumpimports", True),
    (3, "ingest (no-tactics)", True),
    (3, "dumptactics", False),
    (4, "ingest (with-tactics)", False),
])
def test_dump_stage_negative_rc_propagates(dump_calls, stage_idx, stage_name, no_tactics):
    """For each stage, a negative subprocess rc (signal kill) must
    propagate through `if rc != 0` → return rc. A `if rc > 0` mutation
    would let negative slip through to the next stage."""
    dump_calls.behaviors[stage_idx] = -15  # SIGTERM convention
    import scripts.atlas as atlas_mod
    rc = atlas_mod.cmd_dump(_dump_ns(no_tactics=no_tactics))
    assert rc == -15, f"stage `{stage_name}` did not propagate negative rc"
    # Stages AFTER the failing one must not have run.
    assert len(dump_calls.calls) == stage_idx + 1


# ---------------------------------------------------------------------------
# cmd_dump :119 — `bp.mkdir(parents=True, exist_ok=True)` flag mutations.
# ---------------------------------------------------------------------------


def test_dump_mkdir_uses_exist_ok(dump_calls, monkeypatch, tmp_path):
    """`bp.mkdir(parents=True, exist_ok=True)` — if `exist_ok=False`,
    calling cmd_dump twice would raise FileExistsError on the second
    call. Pin by calling twice — second call must not crash."""
    import scripts.atlas as atlas_mod
    # First call creates the dir.
    rc1 = atlas_mod.cmd_dump(_dump_ns())
    assert rc1 == 0
    assert dump_calls.tmp.exists()
    # Reset call recording for the second invocation.
    dump_calls.calls.clear()
    dump_calls.behaviors.clear()
    # Second call must succeed (exist_ok=True semantics).
    rc2 = atlas_mod.cmd_dump(_dump_ns())
    assert rc2 == 0


def test_dump_mkdir_uses_parents(monkeypatch, dump_calls):
    """`parents=True` lets us create nested missing dirs. A
    `parents=False` mutation would fail when the parent doesn't exist.
    """
    import scripts.atlas as atlas_mod
    nested = dump_calls.tmp / "nested" / "deeper"
    monkeypatch.setenv("ATLAS_BLUEPRINT_DIR", str(nested))
    rc = atlas_mod.cmd_dump(_dump_ns())
    assert rc == 0
    assert nested.exists()


# ---------------------------------------------------------------------------
# cmd_q — queries-dir-missing branch.
# ---------------------------------------------------------------------------


def test_q_no_queries_dir_returns_one(monkeypatch, tmp_path):
    """When ATLAS_ROOT/scripts/queries doesn't exist, `cmd_q` with
    `--list` (or no name) hits the `no queries dir at` branch and
    returns 1."""
    import scripts.atlas as atlas_mod
    # Point ATLAS_ROOT at an empty tmpdir (no scripts/queries/).
    monkeypatch.setattr(atlas_mod, "ATLAS_ROOT", tmp_path)
    ns = argparse.Namespace(name=None, list=True, func=None)
    err = io.StringIO()
    with redirect_stderr(err):
        rc = atlas_mod.cmd_q(ns)
    assert rc == 1
    assert "no queries dir" in err.getvalue()


# ---------------------------------------------------------------------------
# build_parser :813 — required=True on the db subparser.
# ---------------------------------------------------------------------------


def test_db_verb_required(run_atlas):
    """`atlas db` (no sub-verb) → argparse errors with exit 2 because
    the db_sub argument is `required=True`."""
    r = run_atlas("db")
    assert r.returncode == 2


# ---------------------------------------------------------------------------
# cmd_serve :210 — index 0 in sys.path.insert(0, ...). A NumberReplacer
# mutation would change the priority; we can't easily test serve without
# importing Flask, so just verify --help still works (port default test
# already in test_cli_boundaries).
# ---------------------------------------------------------------------------


def test_serve_help_works(run_atlas):
    """`atlas serve --help` returns 0 and lists the --port option."""
    r = run_atlas("serve", "--help")
    assert r.returncode == 0
    assert "--port" in r.stdout
    assert "--host" in r.stdout


# ---------------------------------------------------------------------------
# cmd_refs — line 365 / 376 / 379 are around the REFERENCES incoming
# branch direction switches. Mocked tests already cover these but the
# specific NotEq / IsNot mutations might survive when args.direction
# matches "incoming" / "outgoing" / "both" literally.
# ---------------------------------------------------------------------------


def test_refs_direction_outgoing_value(run_atlas):
    """--direction outgoing produces the same output as default."""
    r1 = run_atlas("refs", "Mereology.Ch1.«Reflexivity of parthood»",
                   "--direction", "outgoing")
    r2 = run_atlas("refs", "Mereology.Ch1.«Reflexivity of parthood»")
    assert r1.stdout == r2.stdout
    assert r1.stderr == r2.stderr


def test_refs_direction_incoming_value_specific(run_atlas):
    """`--direction incoming` shows incoming USES but not outgoing."""
    name = "Mereology.Ch1.«Reflexivity of parthood»"
    r = run_atlas("refs", name, "--direction", "incoming")
    assert "← (incoming USES" in r.stdout
    assert "→ (outgoing" not in r.stdout
