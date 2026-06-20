"""Pydantic response models — the wire format for the atlas API.

Every model is JSON-serializable (Pydantic v2 `model_dump_json()`)
and has a stable JSON Schema (`model_json_schema()`). Cartograph and
other TypeScript consumers can codegen types from those schemas via
`quicktype` or `json-schema-to-typescript`.

These models are the contract between atlas and its consumers. Adding
a field is non-breaking; renaming or removing is. Treat changes
accordingly.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class QueryResult(BaseModel):
    """One result set from a query.

    `columns` is the list of column names from the result schema.
    `rows` is a list of rows; each row is a list of values, one per
    column, in column order. Values are whatever JSON can carry —
    backends should coerce native types (e.g. kuzu's `INTERNAL_ID`,
    `LIST`, etc.) into JSON primitives before returning.
    """

    model_config = ConfigDict(extra="forbid")

    columns: list[str] = Field(
        description="Column names in the order rows are laid out."
    )
    rows: list[list[object]] = Field(
        description="Result rows. Each inner list has len == len(columns)."
    )
    row_count: int = Field(
        ge=0, description="Number of rows in `rows`. Redundant with len(rows) for client convenience."
    )


class NodeTable(BaseModel):
    """One node table in the graph schema.

    `properties` is a map of column-name → backend type string. The
    type string isn't normalized across backends — kuzu's `STRING`
    and terminus's `xsd:string` both round-trip — but it's
    introspectable for tooling.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Table name as the backend reports it.")
    properties: dict[str, str] = Field(
        description="Column-name → backend-type-string. May be empty for opaque-row backends."
    )


class RelTable(BaseModel):
    """One relationship table.

    `from_node` and `to_node` are the endpoint node table names.
    `properties` carries any edge metadata columns.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Relationship table name.")
    from_node: str = Field(description="Source node table name.")
    to_node: str = Field(description="Target node table name.")
    properties: dict[str, str] = Field(
        default_factory=dict,
        description="Edge property name → backend-type-string. Empty if the rel carries no payload.",
    )


class Schema(BaseModel):
    """The graph schema as the active backend reports it."""

    model_config = ConfigDict(extra="forbid")

    node_tables: list[NodeTable] = Field(
        description="All node tables in introspection order."
    )
    rel_tables: list[RelTable] = Field(
        description="All relationship tables in introspection order."
    )


class FeatureSet(BaseModel):
    """What does this backend support?

    Consumers inspect this before issuing backend-specific calls. The
    high-level API methods (`find_decl`, etc., as they accrete) are
    always available; this set tells you what additional surface the
    `query()` escape hatch can reach.
    """

    model_config = ConfigDict(extra="forbid")

    backend: str = Field(description="Backend name, e.g. `kuzu`, `terminus`.")
    languages: list[str] = Field(
        description="Query languages the backend accepts via `Atlas.query(lang, text)`."
    )
    can_write: bool = Field(
        description="`True` if the backend supports write queries (`CREATE`, `MERGE`, etc.). atlas itself only writes during `ingest`; consumers should keep this `False`-shaped."
    )
    can_introspect_schema: bool = Field(
        description="`True` if the backend can populate `Atlas.schema()` from the live DB rather than from a sidecar manifest."
    )
