"""
Session-scoped pytest fixtures for the atlas CLI.

One Mereology dump per test run, shared across every test. Tests must
treat the kuzu DB as read-only — no `CREATE` / `MERGE` / mutating
queries, since we only build the DB once.

Fixture set:
  - `atlas_blueprint` (session): tmpdir + `atlas dump --target=Mereology`
    once on entry. Yields the tmpdir Path. Cleanup is automatic via
    pytest's `tmp_path_factory`.
  - `run_atlas` (session): subprocess invoker. `bin/atlas <args>` with
    `ATLAS_BLUEPRINT_DIR` pointed at the session blueprint. Returns the
    `subprocess.CompletedProcess`. Slower but end-to-end (covers
    packaging, env handling, sys.exit). Use for integration smoke tests.
  - `call_atlas` (session): in-process invoker. Imports `scripts.atlas`
    and calls `main(argv)` directly with stdout/stderr captured.
    ~100× faster — turns a 20s/mutant test run into ~200ms. Use for
    bulk assertion suites and mutation testing.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import pytest


ATLAS_ROOT = Path(__file__).resolve().parent.parent
ATLAS_BIN = ATLAS_ROOT / "bin" / "atlas"
TARGET_MODULE = "Mereology"

# Make `scripts.atlas` importable for the in-process fixture.
_SCRIPTS_DIR = str(ATLAS_ROOT / "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)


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
def run_atlas_subprocess(atlas_blueprint: Path):
    """Subprocess-flavored invoker: spawns `bin/atlas <args>` as a
    child process and returns the `CompletedProcess`. Slow (~1s per
    call: fork + Python init + kuzu init) but end-to-end. Use for
    explicit integration coverage.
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


@pytest.fixture(scope="session")
def run_atlas(call_atlas):
    """Default `run_atlas` is the FAST in-process path now. Same
    `(returncode, stdout, stderr)` shape as the subprocess form, so
    existing tests work unchanged.

    Switch a specific test to `run_atlas_subprocess` if you need the
    real subprocess boundary (env handling, sys.exit semantics,
    packaging). For the bulk of show/query/q assertion tests the
    in-process path is behavior-equivalent and ~100× faster.
    """
    return call_atlas


@pytest.fixture(scope="session")
def call_atlas(atlas_blueprint: Path):
    """In-process invoker: `call_atlas("show", "theorem", "5.5")`.

    Imports `scripts.atlas` once, then calls `main(argv)` per
    invocation with stdout/stderr captured into string buffers.
    Returns a `SimpleNamespace` mirroring `subprocess.CompletedProcess`
    (`returncode`, `stdout`, `stderr`) so tests can use the same
    assertion shape as `run_atlas`.

    Cuts per-test overhead from ~1s (subprocess + Python + kuzu init)
    to ~50ms (just the kuzu query) by reusing the imported module.
    Mutations of `scripts/atlas.py` are visible because cosmic-ray
    edits the file before pytest imports it; cosmic-ray's per-mutant
    pytest process gets a fresh import.

    Sets `ATLAS_BLUEPRINT_DIR` before each call so the in-process
    `_blueprint_dir()` resolver picks up the session blueprint.
    Subprocess callers see the same value via the env var.
    """
    import scripts.atlas as atlas_mod

    os.environ["ATLAS_BLUEPRINT_DIR"] = str(atlas_blueprint)

    def _call(*args: str):
        argv = list(args)
        buf_out, buf_err = io.StringIO(), io.StringIO()
        rc: int = 0
        try:
            with redirect_stdout(buf_out), redirect_stderr(buf_err):
                rc = atlas_mod.main(argv)
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        return SimpleNamespace(
            returncode=rc,
            stdout=buf_out.getvalue(),
            stderr=buf_err.getvalue(),
        )

    return _call
