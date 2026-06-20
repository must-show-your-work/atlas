"""Top-level `Atlas` class — the public API surface.

Wraps a `StorageBackend` and re-exposes the Protocol's contract
through stable, documented methods. Higher-level convenience
methods (`find_decl`, `complexes_at_level`, etc.) will accrete here
as consumer patterns prove themselves.
"""

from __future__ import annotations

from pathlib import Path

from atlas_api.backends import KuzuBackend, StorageBackend
from atlas_api.models import FeatureSet, QueryResult, Schema


class Atlas:
    """The atlas graph handle.

    Open one with `Atlas.open(path)`; the kuzu backend is the default.
    `Atlas` itself is backend-agnostic — it delegates everything to
    the wrapped `StorageBackend`. Replace the backend by passing your
    own to the constructor or by extending `Atlas.open()`'s dispatch
    when new backends land.

    Threading: kuzu is not goroutine-safe and we open in read-only
    mode by default. One `Atlas` per logical owner; share by sending
    queries, not by sharing the handle across threads.
    """

    def __init__(self, backend: StorageBackend):
        self._backend = backend

    # ------------------------------------------------------------------
    # Lifecycle.
    # ------------------------------------------------------------------

    @classmethod
    def open(
        cls,
        db_path: str | Path,
        *,
        backend: str = "kuzu",
        read_only: bool = True,
    ) -> "Atlas":
        """Open an atlas graph DB.

        `db_path` points at the on-disk artifact for the chosen
        backend (e.g. `<bp>/graph.kuzu` for the kuzu backend).
        `backend` selects the impl; `kuzu` is the only registered
        backend in Phase 1. `read_only` is honored by the backend if
        it supports the distinction.

        Raises `ValueError` for an unknown backend name.
        """
        path = Path(db_path)
        if backend == "kuzu":
            return cls(KuzuBackend(path, read_only=read_only))
        raise ValueError(f"unknown backend: {backend!r} (known: kuzu)")

    # ------------------------------------------------------------------
    # Core surface — escape hatch + introspection.
    # ------------------------------------------------------------------

    def query(self, lang: str, text: str) -> QueryResult:
        """Execute an arbitrary query in the backend's native language.

        `lang` is the query language tag (e.g. `"cypher"` for kuzu,
        `"woql"` for terminus). Backends raise `ValueError` for
        unsupported languages — inspect `Atlas.features.languages`
        first if you're writing portable code.

        Returns a `QueryResult` with the column names, the row data,
        and a row-count convenience field.
        """
        return self._backend.query(lang, text)

    def schema(self) -> Schema:
        """Return the graph schema (node tables, rel tables, properties).

        Backends that can introspect the live DB return a populated
        `Schema`; backends that ship with a fixed schema can return
        a manifest. Either way the returned shape is the same.
        """
        return self._backend.schema()

    @property
    def features(self) -> FeatureSet:
        """Capability snapshot for the active backend."""
        return self._backend.features

    @property
    def backend(self) -> str:
        """Name of the active backend (`kuzu`, `terminus`, etc.)."""
        return self._backend.name
