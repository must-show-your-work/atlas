"""
Phase-1 atlas_api tests, against the Mereology fixture.

Pins the public API surface — open/query/schema/features — and the
wire format of every Pydantic model. The JSON Schema generated from
the models drives TypeScript codegen on the cartograph side; if a
field rename slips through here, the schema-test below catches it.
"""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def atlas(atlas_blueprint: Path):
    """Open the Mereology fixture once per session."""
    from atlas_api import Atlas
    return Atlas.open(atlas_blueprint / "graph.kuzu")


# ---------------------------------------------------------------------------
# Lifecycle.
# ---------------------------------------------------------------------------


def test_open_returns_atlas(atlas_blueprint):
    from atlas_api import Atlas
    a = Atlas.open(atlas_blueprint / "graph.kuzu")
    assert isinstance(a, Atlas)


def test_open_unknown_backend_errors(atlas_blueprint):
    from atlas_api import Atlas
    with pytest.raises(ValueError, match="unknown backend"):
        Atlas.open(atlas_blueprint / "graph.kuzu", backend="nope")


def test_backend_name(atlas):
    assert atlas.backend == "kuzu"


# ---------------------------------------------------------------------------
# features
# ---------------------------------------------------------------------------


def test_features_shape(atlas):
    """FeatureSet has exactly the four expected fields."""
    from atlas_api import FeatureSet
    f = atlas.features
    assert isinstance(f, FeatureSet)
    assert f.backend == "kuzu"
    assert f.languages == ["cypher"]
    assert f.can_write is False  # we opened read-only
    assert f.can_introspect_schema is True


def test_features_json_serializable(atlas):
    """`model_dump_json()` round-trips through json without loss."""
    import json
    f = atlas.features
    s = f.model_dump_json()
    parsed = json.loads(s)
    assert parsed == {
        "backend": "kuzu",
        "languages": ["cypher"],
        "can_write": False,
        "can_introspect_schema": True,
    }


# ---------------------------------------------------------------------------
# query
# ---------------------------------------------------------------------------


def test_query_count_commentary(atlas):
    """Mereology has 39 Commentary nodes (matches existing
    test_query.py assertion)."""
    r = atlas.query("cypher", "MATCH (c:Commentary) RETURN count(c) AS n")
    assert r.columns == ["n"]
    assert r.rows == [[39]]
    assert r.row_count == 1


def test_query_returns_pydantic_model(atlas):
    from atlas_api import QueryResult
    r = atlas.query("cypher", "MATCH (d:Decl) RETURN d.name LIMIT 3")
    assert isinstance(r, QueryResult)


def test_query_row_count_matches_rows(atlas):
    """`row_count` is always `len(rows)` — pin the invariant."""
    r = atlas.query("cypher", "MATCH (d:Decl) RETURN d.name LIMIT 5")
    assert r.row_count == len(r.rows)
    assert r.row_count == 5


def test_query_unsupported_language_raises(atlas):
    """Non-cypher language → ValueError. Pins the contract that
    backends declare their languages and refuse unknown ones."""
    with pytest.raises(ValueError, match="cypher"):
        atlas.query("sparql", "SELECT * WHERE {?s ?p ?o}")


def test_query_rows_are_json_clean(atlas):
    """Every row value is a JSON primitive (str / int / float / bool /
    list / dict / None). Pin via `json.dumps` on the dump."""
    import json
    r = atlas.query(
        "cypher",
        "MATCH (d:Decl) RETURN d.name, d.atlas_kind, d.arity LIMIT 3",
    )
    s = json.dumps(r.model_dump())
    assert "Mereology" in s


def test_query_empty_result(atlas):
    """A cypher query matching no rows returns `row_count == 0`."""
    r = atlas.query(
        "cypher",
        "MATCH (d:Decl {atlas_kind: 'imaginary'}) RETURN d.name",
    )
    assert r.rows == []
    assert r.row_count == 0


# ---------------------------------------------------------------------------
# schema
# ---------------------------------------------------------------------------


def test_schema_contains_known_tables(atlas):
    """Schema lists at minimum the Commentary, Decl, Module, Complex,
    Tactic, TacticOccurrence node tables."""
    s = atlas.schema()
    names = {t.name for t in s.node_tables}
    for expected in {"Commentary", "Decl", "Module", "Complex",
                     "Tactic", "TacticOccurrence"}:
        assert expected in names, f"missing node table: {expected}"


def test_schema_node_table_properties(atlas):
    """Commentary table reports its 14 columns by name."""
    s = atlas.schema()
    commentary = next(t for t in s.node_tables if t.name == "Commentary")
    for col in ("id", "target_kind", "target_num", "external_target",
                "decl", "tags", "aliases", "suppressed"):
        assert col in commentary.properties


def test_schema_rel_tables(atlas):
    """Rel tables surface with their endpoint nodes."""
    s = atlas.schema()
    names = {t.name for t in s.rel_tables}
    for expected in {"USES", "DECLARED_IN", "IMPORTS", "COMMENTS_ON",
                     "MEMBER_OF", "CONTAINS", "ALTERNATE_OF"}:
        assert expected in names, f"missing rel table: {expected}"


def test_schema_uses_endpoints(atlas):
    """USES is Decl → Decl."""
    s = atlas.schema()
    uses = next(t for t in s.rel_tables if t.name == "USES")
    assert uses.from_node == "Decl"
    assert uses.to_node == "Decl"


def test_schema_commentsOn_endpoints(atlas):
    """COMMENTS_ON is Commentary → Decl."""
    s = atlas.schema()
    co = next(t for t in s.rel_tables if t.name == "COMMENTS_ON")
    assert co.from_node == "Commentary"
    assert co.to_node == "Decl"


def test_schema_json_serializable(atlas):
    """`Schema.model_dump_json()` round-trips through json."""
    import json
    s = atlas.schema()
    parsed = json.loads(s.model_dump_json())
    assert "node_tables" in parsed
    assert "rel_tables" in parsed


# ---------------------------------------------------------------------------
# JSON Schema contract — what cartograph's codegen sees.
# ---------------------------------------------------------------------------


def test_query_result_json_schema_has_columns_rows_row_count():
    """`QueryResult.model_json_schema()` lists exactly the three
    documented fields. Adding a field is non-breaking; renaming or
    removing one breaks downstream type codegen."""
    from atlas_api import QueryResult
    js = QueryResult.model_json_schema()
    props = js["properties"]
    assert set(props.keys()) == {"columns", "rows", "row_count"}


def test_feature_set_json_schema_has_all_fields():
    from atlas_api import FeatureSet
    js = FeatureSet.model_json_schema()
    assert set(js["properties"].keys()) == {
        "backend", "languages", "can_write", "can_introspect_schema"
    }


def test_schema_json_schema_has_node_and_rel_tables():
    from atlas_api import Schema as SchemaModel
    js = SchemaModel.model_json_schema()
    assert set(js["properties"].keys()) == {"node_tables", "rel_tables"}


def test_models_reject_extra_fields():
    """`extra='forbid'` is set on every model so consumers writing
    against the typed schema don't silently accept payloads with
    extra fields. Pin the behavior."""
    from atlas_api import FeatureSet
    with pytest.raises(Exception):
        FeatureSet(
            backend="kuzu",
            languages=["cypher"],
            can_write=False,
            can_introspect_schema=True,
            extra_garbage="should reject",
        )
