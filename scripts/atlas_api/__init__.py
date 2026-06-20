"""atlas_api — the public, backend-agnostic API for atlas graphs.

Phase 1 surface (this is the SPEC the eventual Rust port will match):

  - `Atlas`: the top-level handle. Open one with `Atlas.open(path)`.
    Wraps a `StorageBackend` and exposes a small, stable surface that
    downstream consumers (cartograph, CLI, programmatic callers) build
    against.

  - `Atlas.query(lang, text)`: arbitrary query in the backend's native
    language. Returns a `QueryResult` (columns + rows + row_count).
    This is the escape hatch — it trades portability for power. Code
    written against `query` is backend-specific.

  - `Atlas.schema()`: the graph schema (node tables, rel tables,
    properties). Returns a `Schema` (Pydantic, JSON-serializable).

  - `Atlas.features`: a `FeatureSet` describing what the active
    backend supports (languages, write capability, etc.). Consumers
    inspect this before reaching for backend-specific functionality.

Higher-level methods (`find_decl`, `complexes_at_level`, etc.) will
accrete here as consumer patterns prove themselves. Those are the
*portable* surface — code written against them survives backend
swaps (kuzu, terminus, future backends).

Backend abstraction lives at `atlas_api.backends`. Concrete impls
register themselves so `Atlas.open(backend="terminus", ...)` can
dispatch by name when more land.
"""

from __future__ import annotations

from atlas_api.api import Atlas
from atlas_api.models import (
    FeatureSet,
    NodeTable,
    QueryResult,
    RelTable,
    Schema,
)
from atlas_api.numbering import (
    AtlasSegment,
    atlas_sort_key,
    parse_atlas_number,
    parse_atlas_segment,
)
from atlas_api.backends import StorageBackend

__all__ = [
    "Atlas",
    "AtlasSegment",
    "FeatureSet",
    "NodeTable",
    "QueryResult",
    "RelTable",
    "Schema",
    "StorageBackend",
    "atlas_sort_key",
    "parse_atlas_number",
    "parse_atlas_segment",
]
