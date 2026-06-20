"""Kuzu backend for atlas_api.

Opens a kuzu Database at a given path (read-only by default — atlas's
graph DB is a published artifact) and translates the
`StorageBackend` Protocol into kuzu's native API.

Schema introspection uses kuzu's `CALL show_tables() RETURN *` /
`CALL table_info(...) RETURN *` catalog views. Row coercion converts
kuzu native types (`INTERNAL_ID`, `LIST`, `NODE`, …) into JSON
primitives so `QueryResult.rows` is wire-clean.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from atlas_api.models import FeatureSet, NodeTable, QueryResult, RelTable, Schema


class KuzuBackend:
    """`StorageBackend`-conformant implementation backed by kuzu.

    Constructor is intentionally lazy about importing kuzu so the
    package can be partially loaded in environments where kuzu isn't
    installed (e.g. JSON-Schema codegen).
    """

    def __init__(self, db_path: Path, read_only: bool = True):
        import kuzu  # local import — kuzu is heavy (C++ extension)

        self._db_path = db_path
        self._read_only = read_only
        self._db = kuzu.Database(str(db_path), read_only=read_only)
        self._conn = kuzu.Connection(self._db)

    @property
    def name(self) -> str:
        return "kuzu"

    @property
    def features(self) -> FeatureSet:
        return FeatureSet(
            backend="kuzu",
            languages=["cypher"],
            can_write=not self._read_only,
            can_introspect_schema=True,
        )

    def query(self, lang: str, text: str) -> QueryResult:
        """Run an arbitrary cypher query.

        Raises `ValueError` for non-cypher languages — kuzu's only
        query language is its cypher dialect. Coerces every row value
        through `_coerce` so the result is JSON-serializable.
        """
        if lang != "cypher":
            raise ValueError(
                f"kuzu backend supports lang='cypher' only; got lang={lang!r}"
            )
        rs = self._conn.execute(text)
        cols: list[str] = rs.get_column_names()
        rows: list[list[object]] = []
        while rs.has_next():
            raw = rs.get_next()
            rows.append([_coerce(v) for v in raw])
        return QueryResult(columns=cols, rows=rows, row_count=len(rows))

    def schema(self) -> Schema:
        """Introspect node + rel tables from kuzu's catalog.

        Uses `CALL show_tables()` for the table list, then
        `CALL table_info(<name>)` for column-level type info.
        Rel tables additionally surface their endpoint node tables
        via `CALL show_connection(...)` — falls back to empty
        endpoints if the catalog view isn't available on this kuzu
        version.
        """
        tables_rs = self._conn.execute("CALL show_tables() RETURN *")
        # show_tables() columns: id, name, type, database, comment
        # (column shape varies slightly across kuzu versions; pull by
        # column name rather than positional index for stability).
        col_names = tables_rs.get_column_names()
        i_name = col_names.index("name")
        i_type = col_names.index("type")

        node_tables: list[NodeTable] = []
        rel_tables: list[RelTable] = []

        while tables_rs.has_next():
            row = tables_rs.get_next()
            tname = row[i_name]
            ttype = row[i_type]
            props = self._props_for_table(tname)
            if ttype == "NODE":
                node_tables.append(NodeTable(name=tname, properties=props))
            elif ttype == "REL":
                src, dst = self._endpoints_for_rel(tname)
                rel_tables.append(
                    RelTable(
                        name=tname, from_node=src, to_node=dst, properties=props
                    )
                )
        return Schema(node_tables=node_tables, rel_tables=rel_tables)

    # ------------------------------------------------------------------
    # Internals.
    # ------------------------------------------------------------------

    def _props_for_table(self, tname: str) -> dict[str, str]:
        """Per-column type strings from `CALL table_info(<name>)`."""
        rs = self._conn.execute(f"CALL table_info('{tname}') RETURN *")
        cols = rs.get_column_names()
        i_name = cols.index("name")
        i_type = cols.index("type")
        out: dict[str, str] = {}
        while rs.has_next():
            r = rs.get_next()
            out[str(r[i_name])] = str(r[i_type])
        return out

    def _endpoints_for_rel(self, tname: str) -> tuple[str, str]:
        """Source + target node tables for a rel.

        kuzu exposes this via `CALL show_connection('<rel>') RETURN *`.
        Returns `("", "")` on any error so schema introspection stays
        best-effort.
        """
        try:
            rs = self._conn.execute(f"CALL show_connection('{tname}') RETURN *")
            cols = rs.get_column_names()
            i_src = cols.index("source table name")
            i_dst = cols.index("destination table name")
            if rs.has_next():
                r = rs.get_next()
                return str(r[i_src]), str(r[i_dst])
        except Exception:
            pass
        return "", ""


def _coerce(v: Any) -> object:
    """Map kuzu's native types to JSON-compatible primitives.

    kuzu returns standard Python types for most cases (str, int,
    float, bool, list, dict, None). The only common rough edge is
    `INTERNAL_ID` (dict-shaped already) and dates/timestamps — those
    pass through as strings or dicts.
    """
    if v is None:
        return None
    if isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, list):
        return [_coerce(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _coerce(x) for k, x in v.items()}
    # Fallback: stringify whatever it is so the wire stays JSON-clean.
    return str(v)
