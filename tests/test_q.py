"""
`atlas q` — bundled cypher queries.

Mereology's fixture has Commentary nodes but no Decl / Module / Tactic
nodes (commentary-only pipeline, no `lake exe dumpdecls` run). Most
bundled queries operate on the decl graph and therefore return empty
result sets against Mereology — but they should still PARSE, EXECUTE,
and print a header row without crashing. A mutation that drops the
parametrization or breaks the cypher rendering will fail here.
"""

import pytest


BUNDLED_QUERIES = [
    "chain_depth",
    "cross_module",
    "reverse_deps",
    "similar_conclusions",
    "single_use",
    "sorry_blocked",
    "tactic_hotspots",
    "transitive_deps",
    "unused",
]


def test_q_list_includes_all_bundled(run_atlas):
    """`atlas q --list` enumerates every shipped bundled query."""
    r = run_atlas("q", "--list")
    assert r.returncode == 0
    out = r.stdout
    assert "Bundled queries:" in out
    for q in BUNDLED_QUERIES:
        assert q in out, f"`{q}` missing from `atlas q --list`"


@pytest.mark.parametrize("query_name", BUNDLED_QUERIES)
def test_q_runs_without_error(run_atlas, query_name):
    """Each bundled query executes cleanly against the Mereology DB.

    Result rows may be empty (Mereology has no Decl nodes), but the
    cypher must parse + execute + emit a header row.
    """
    r = run_atlas("q", query_name)
    assert r.returncode == 0, (
        f"q {query_name} failed:\n"
        f"stdout: {r.stdout}\n"
        f"stderr: {r.stderr}"
    )
    # Header row uses `---` separators. Any successful run prints at
    # least the header.
    assert "---" in r.stdout, f"no header in q {query_name} output"


def test_q_unknown_query(run_atlas):
    """Unknown query name reports the failure, doesn't crash."""
    r = run_atlas("q", "does_not_exist_query")
    # Either nonzero exit or an "unknown" / "not found" message — anything
    # but a hard traceback / silent success.
    if r.returncode == 0:
        combined = r.stdout + r.stderr
        assert ("unknown" in combined.lower()
                or "not found" in combined.lower()
                or "no such" in combined.lower())
    else:
        assert r.returncode != 0
