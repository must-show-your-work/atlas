"""
`atlas dump` end-to-end coverage.

The session-scoped Mereology fixture skips the dump entirely (reuses
a pre-built blueprint), which means cmd_dump itself has no coverage.
These tests run the dump pipeline against a per-test tmpdir so
mutations in cmd_dump get killed.

Each dump test is structured to:
  - Run via the in-process `call_atlas` fixture (same speed model
    as other tests).
  - Use its OWN tmpdir for the blueprint dir, so the session
    blueprint isn't disturbed.
  - Pass through `ATLAS_BLUEPRINT_DIR` for the duration of the
    call.

Costs ~10-30s per test (lake + dump + ingest). With pytest -x
(cosmic-ray default), these tests only run when all earlier tests
pass — i.e. for mutants that the fast tests didn't kill — so the
amortized cost is low.
"""

import os
from pathlib import Path

import pytest


def test_dump_no_target_returns_two(call_atlas):
    """`atlas dump` with no target and no `ATLAS_TARGET_MODULE` env
    var → exit 2 with a usage hint. Kills the `return 2` mutation."""
    # Temporarily clear the target env var.
    old = os.environ.pop("ATLAS_TARGET_MODULE", None)
    try:
        r = call_atlas("dump")
        assert r.returncode == 2
        assert "no target module given" in r.stderr
    finally:
        if old is not None:
            os.environ["ATLAS_TARGET_MODULE"] = old


@pytest.mark.slow
def test_dump_target_via_flag_succeeds(call_atlas, tmp_path):
    """`atlas dump --target=Mereology --no-tactics` against a fresh
    tmpdir runs the full pipeline and produces a kuzu DB.

    Slow (~10-20s). Skipped if the runtime env can't find `lake`
    (e.g. running tests outside `nix develop`).
    """
    import shutil
    if shutil.which("lake") is None:
        pytest.skip("lake not on PATH — skipping dump end-to-end test")

    old_bp = os.environ.get("ATLAS_BLUEPRINT_DIR")
    os.environ["ATLAS_BLUEPRINT_DIR"] = str(tmp_path)
    try:
        r = call_atlas("dump", "--target=Mereology", "--no-tactics")
        assert r.returncode == 0, (
            f"dump failed:\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}"
        )
        # Kuzu DB materializes at <bp>/graph.kuzu.
        assert (tmp_path / "graph.kuzu").exists()
        assert (tmp_path / "commentary.json").exists()
        assert (tmp_path / "decls.json").exists()
        assert (tmp_path / "modules.json").exists()
    finally:
        # Restore env for session fixture.
        if old_bp is None:
            os.environ.pop("ATLAS_BLUEPRINT_DIR", None)
        else:
            os.environ["ATLAS_BLUEPRINT_DIR"] = old_bp


@pytest.mark.slow
def test_dump_target_via_env_var_succeeds(call_atlas, tmp_path):
    """`atlas dump` picks up `ATLAS_TARGET_MODULE` from the env when
    no `--target` flag is given. Pins the env-var precedence."""
    import shutil
    if shutil.which("lake") is None:
        pytest.skip("lake not on PATH")

    old_bp = os.environ.get("ATLAS_BLUEPRINT_DIR")
    old_target = os.environ.get("ATLAS_TARGET_MODULE")
    os.environ["ATLAS_BLUEPRINT_DIR"] = str(tmp_path)
    os.environ["ATLAS_TARGET_MODULE"] = "Mereology"
    try:
        r = call_atlas("dump", "--no-tactics")
        assert r.returncode == 0, (
            f"dump (env-target) failed:\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}"
        )
        assert (tmp_path / "graph.kuzu").exists()
    finally:
        if old_bp is None:
            os.environ.pop("ATLAS_BLUEPRINT_DIR", None)
        else:
            os.environ["ATLAS_BLUEPRINT_DIR"] = old_bp
        if old_target is None:
            os.environ.pop("ATLAS_TARGET_MODULE", None)
        else:
            os.environ["ATLAS_TARGET_MODULE"] = old_target


@pytest.mark.slow
def test_dump_no_tactics_placeholder_tactics_json(call_atlas, tmp_path):
    """With `--no-tactics`, the pipeline writes `tactics.json = []`
    as a placeholder so the ingest pass doesn't bail. Pins the
    placeholder content (not just existence)."""
    import shutil
    if shutil.which("lake") is None:
        pytest.skip("lake not on PATH")

    old_bp = os.environ.get("ATLAS_BLUEPRINT_DIR")
    os.environ["ATLAS_BLUEPRINT_DIR"] = str(tmp_path)
    try:
        r = call_atlas("dump", "--target=Mereology", "--no-tactics")
        assert r.returncode == 0, f"dump failed: {r.stderr}"
        tactics = tmp_path / "tactics.json"
        assert tactics.exists()
        # Placeholder = bare JSON array.
        assert tactics.read_text().strip() == "[]"
    finally:
        if old_bp is None:
            os.environ.pop("ATLAS_BLUEPRINT_DIR", None)
        else:
            os.environ["ATLAS_BLUEPRINT_DIR"] = old_bp
