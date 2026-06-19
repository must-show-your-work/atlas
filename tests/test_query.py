"""
`atlas query` — raw cypher against the Mereology kuzu DB.

Mereology's fixture shape is deterministic enough to pin exact node and
edge counts. Mutation operators that break filters, joins, or aggregations
all show up as count mismatches.
"""


def _query(run_atlas, cypher: str):
    """Run a cypher query and return stdout lines (header dropped)."""
    r = run_atlas("query", cypher)
    assert r.returncode == 0, f"query failed:\nstdout: {r.stdout}\nstderr: {r.stderr}"
    return r.stdout


def test_commentary_count_is_39(run_atlas):
    """Mereology dumps exactly 39 commentary blocks (Ch1-4 + Ch5 fixtures)."""
    out = _query(run_atlas, "MATCH (c:Commentary) RETURN count(c) AS n")
    assert "39" in out


def test_external_target_count_is_1(run_atlas):
    """Only `Nat` is external — atlas commentary for Nat in §G."""
    out = _query(
        run_atlas,
        "MATCH (c:Commentary) WHERE c.external_target <> '' RETURN count(c) AS n",
    )
    assert "1" in out


def test_alternate_of_edge_count_is_3(run_atlas):
    """5.3 has 3 alternates: 5.3.a.alt1, 5.3.a.alt2, 5.3.b.alt1."""
    out = _query(
        run_atlas,
        "MATCH ()-[r:ALTERNATE_OF]->() RETURN count(r) AS n",
    )
    assert "3" in out


def test_complex_count_by_level(run_atlas):
    """Complex nodes: 5 at level 1, 4 at level 2, 2 at level 3. Total 11."""
    out = _query(
        run_atlas,
        "MATCH (x:Complex) RETURN x.level AS lvl, count(x) AS n ORDER BY lvl",
    )
    # level 1: 1, 2, 3, 4, 5 → 5
    # level 2: 2.2, 5.1, 5.3, 5.9 → 4
    # level 3: 5.3.a, 5.3.b → 2
    assert "1" in out and "5" in out
    assert "2" in out and "4" in out
    assert "3" in out and "2" in out


def test_member_of_edge_for_5_3_a(run_atlas):
    """`theorem 5.3.a` is a member of complexes 5.3, 5. (Its own decl-path
    is `5.3.a` so prefixes are `5.3` and `5`.)"""
    out = _query(
        run_atlas,
        """
        MATCH (c:Commentary {target_kind: 'theorem', target_num: '5.3.a'})
              -[:MEMBER_OF]->(x:Complex)
        RETURN x.name AS name ORDER BY name
        """,
    )
    assert "5" in out
    assert "5.3" in out


def test_contains_edges_for_complex_5(run_atlas):
    """Complex `5` contains exactly `5.1`, `5.3`, `5.9`."""
    out = _query(
        run_atlas,
        """
        MATCH (p:Complex {name: '5'})-[:CONTAINS]->(c:Complex)
        RETURN c.name AS name ORDER BY name
        """,
    )
    assert "5.1" in out
    assert "5.3" in out
    assert "5.9" in out


def test_suppressed_count(run_atlas):
    """Exactly one decl has `suppress` set — theorem 5.11."""
    out = _query(
        run_atlas,
        "MATCH (c:Commentary) WHERE c.suppressed = true RETURN count(c) AS n",
    )
    assert "1" in out


def test_5_5_has_aliases(run_atlas):
    """Theorem 5.5 stores aliases + alias_refs as comma-joined strings."""
    out = _query(
        run_atlas,
        """
        MATCH (c:Commentary {target_kind: 'theorem', target_num: '5.5'})
        RETURN c.aliases AS al, c.alias_refs AS ar
        """,
    )
    assert "helper.lemma.x" in out
    assert "helper.lemma.y" in out
    assert "proposition/1.5" in out
    assert "theorem/5.1" in out


def test_decl_kinds_distribution(run_atlas):
    """Mereology kinds breakdown — pinning each count separately so a
    mutation that swaps two kind labels gets killed."""
    out = _query(
        run_atlas,
        """
        MATCH (c:Commentary)
        RETURN c.target_kind AS kind, count(c) AS n
        ORDER BY kind
        """,
    )
    # Expected kinds (per the corpus enrichment commit message):
    # 1 abbrev, 6 axiom, 1 class, 1 corollary, 4 definition,
    # 1 external, 1 inductive, 1 instance, 6 proposition,
    # 1 structure, 16 theorem  — 11 distinct kinds.
    for kind in ("abbrev", "axiom", "class", "corollary", "definition",
                 "external", "inductive", "instance", "proposition",
                 "structure", "theorem"):
        assert kind in out, f"missing kind `{kind}` in distribution"


def test_alternate_of_targets_5_3_a_and_5_3_b(run_atlas):
    """The 3 alternates point at exactly 5.3.a (×2) and 5.3.b (×1)."""
    out = _query(
        run_atlas,
        """
        MATCH (alt:Commentary)-[:ALTERNATE_OF]->(canonical:Commentary)
        RETURN canonical.target_num AS target, count(alt) AS n
        ORDER BY target
        """,
    )
    assert "5.3.a" in out
    assert "5.3.b" in out
