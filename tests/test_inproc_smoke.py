"""
In-process invocation smoke tests.

Confirms `call_atlas` (the in-process fixture) returns the same
shape as `run_atlas` (subprocess fixture) for a representative
sample of verbs. Used as a canary that the in-process path stays
behavior-equivalent to subprocess. The bulk of fast assertions
live in `test_inproc_*` files.
"""


def test_inproc_show_theorem(call_atlas):
    """Two-arg show form via in-process."""
    r = call_atlas("show", "theorem", "5.1")
    assert r.returncode == 0
    assert "Commentary: theorem/5.1" in r.stdout
    assert "display_name    : Proper part composes left with parthood" in r.stdout


def test_inproc_query(call_atlas):
    """Raw cypher via in-process."""
    r = call_atlas("query", "MATCH (d:Decl) RETURN count(d) AS n")
    assert r.returncode == 0
    assert "38" in r.stdout


def test_inproc_q_bundled(call_atlas):
    """Bundled query via in-process."""
    r = call_atlas("q", "--list")
    assert r.returncode == 0
    assert "Bundled queries:" in r.stdout


def test_inproc_help(call_atlas):
    """`--help` via in-process. argparse exits via SystemExit(0)."""
    r = call_atlas("--help")
    assert r.returncode == 0
    assert "dump" in r.stdout
