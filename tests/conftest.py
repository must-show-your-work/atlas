"""
Session-scoped pytest fixtures for the atlas CLI.

One Mereology dump per test run, shared across every test. Tests must
treat the kuzu DB as read-only — no `CREATE` / `MERGE` / mutating
queries, since we only build the DB once.

Fixture set:
  - `atlas_blueprint` (session): tmpdir + `atlas dump --target=Mereology`
    once on entry. Yields the tmpdir Path. Cleanup is automatic via
    pytest's `tmp_path_factory`.
  - `run_atlas` (session): function fixture returning a helper that
    invokes `atlas <args>` with `ATLAS_BLUEPRINT_DIR` pointed at the
    session blueprint. Returns the `subprocess.CompletedProcess`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest


ATLAS_ROOT = Path(__file__).resolve().parent.parent
ATLAS_BIN = ATLAS_ROOT / "bin" / "atlas"
TARGET_MODULE = "Mereology"


@pytest.fixture(scope="session")
def atlas_blueprint(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Dump Mereology once into a session-scoped tmpdir.

    Equivalent to RSpec's `before(:all)` + `after(:all)` — every test in
    the session shares one kuzu DB. tmpdir cleanup happens automatically
    when pytest tears down the session.

    Mutation-testing fast path: if `ATLAS_FIXTURE_BLUEPRINT` points at
    an existing kuzu DB, reuse it and skip the dump entirely. Mutations
    of `scripts/atlas.py` don't change the Lean output, so the same
    pre-built blueprint serves every mutant pytest run — turns a
    ~45s-per-mutant rebuild into a near-zero fixture cost.
    """
    fixed = os.environ.get("ATLAS_FIXTURE_BLUEPRINT")
    if fixed:
        bp = Path(fixed)
        db_path = bp / "graph.kuzu"
        if db_path.exists():
            return bp
        pytest.fail(
            f"ATLAS_FIXTURE_BLUEPRINT={fixed} but no kuzu DB at {db_path}. "
            f"Pre-build with `atlas dump --target Mereology` and point the "
            f"env var at the blueprint dir before invoking pytest.",
            pytrace=False,
        )
    bp = tmp_path_factory.mktemp("atlas_blueprint")
    env = {**os.environ, "ATLAS_BLUEPRINT_DIR": str(bp)}
    proc = subprocess.run(
        [str(ATLAS_BIN), "dump", "--target", TARGET_MODULE],
        cwd=ATLAS_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        pytest.fail(
            f"atlas dump --target={TARGET_MODULE} failed in fixture setup\n"
            f"stdout:\n{proc.stdout}\n"
            f"stderr:\n{proc.stderr}",
            pytrace=False,
        )
    db_path = bp / "graph.kuzu"
    if not db_path.exists():
        pytest.fail(
            f"fixture: dump succeeded but no kuzu DB at {db_path}",
            pytrace=False,
        )
    return bp


@pytest.fixture(scope="session")
def run_atlas(atlas_blueprint: Path):
    """Return a helper that invokes `atlas <args>` against the session blueprint.

    Always runs with `cwd=ATLAS_ROOT` and `ATLAS_BLUEPRINT_DIR` pointed at
    the session blueprint dir. Returns the raw CompletedProcess so tests
    can assert on `returncode`, `stdout`, `stderr` individually.
    """

    def _run(*args: str, check: bool = False) -> subprocess.CompletedProcess:
        env = {**os.environ, "ATLAS_BLUEPRINT_DIR": str(atlas_blueprint)}
        return subprocess.run(
            [str(ATLAS_BIN), *args],
            cwd=ATLAS_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=check,
        )

    return _run
