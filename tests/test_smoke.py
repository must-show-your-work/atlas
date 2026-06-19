"""
Smoke tests for the remaining CLI verbs + global behaviors.

`stats` and `check` are currently stubs, so we just confirm they
exit 0 and identify themselves. Once they're implemented, these
tests should be expanded with real assertions.

Other verbs covered: `version`, `--help`, unknown-verb dispatch.
"""

import subprocess
from pathlib import Path

import pytest


def test_version_prints_atlas(run_atlas):
    """`atlas version` exits 0 and mentions `atlas`."""
    r = run_atlas("version")
    assert r.returncode == 0
    assert "atlas" in r.stdout.lower()


def test_top_level_help_lists_all_verbs(run_atlas):
    """`atlas --help` enumerates every known verb in the usage block."""
    r = run_atlas("--help")
    assert r.returncode == 0
    out = r.stdout
    # All verbs from the parser tree should appear in the help text.
    for verb in ("dump", "import", "serve", "query", "q", "refs",
                 "show", "stats", "check", "db", "version"):
        assert verb in out, f"verb `{verb}` missing from --help"


def test_stats_stub(run_atlas):
    """`atlas stats` is a stub but exits 0 and prints stub marker."""
    r = run_atlas("stats")
    assert r.returncode == 0
    assert "stats" in (r.stdout + r.stderr).lower()


def test_check_stub(run_atlas):
    """`atlas check` is a stub but exits 0 and prints stub marker."""
    r = run_atlas("check")
    assert r.returncode == 0
    assert "check" in (r.stdout + r.stderr).lower()


def test_no_verb_shows_help_or_errors(run_atlas):
    """Running `atlas` with no verb prints usage to stderr."""
    r = run_atlas()
    # argparse with required subparser exits nonzero and prints usage.
    combined = r.stdout + r.stderr
    assert "usage" in combined.lower() or r.returncode != 0


def test_unknown_verb_errors(run_atlas):
    """Unknown verb name exits nonzero with an argparse error."""
    r = run_atlas("not-a-real-verb")
    assert r.returncode != 0
