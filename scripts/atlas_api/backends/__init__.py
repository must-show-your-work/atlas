"""Backend abstraction for atlas_api.

`StorageBackend` is a Protocol that concrete backends implement. The
top-level `Atlas` class wraps any `StorageBackend`-conformant object
and delegates query / schema / features to it.

Add a new backend by:

  1. Creating `atlas_api/backends/<name>.py` with a class that satisfies
     `StorageBackend` (duck-typed Protocol — no `register`, no MRO).
  2. Adding a dispatch arm in `Atlas.open(..., backend="<name>")`.
  3. Setting `FeatureSet.backend = "<name>"` on the instance.

The Protocol is intentionally minimal in Phase 1. Higher-level
methods land on `Atlas` directly, not on the backend, so backend
authors only have to implement `query` + `schema` + `features` to
participate. atlas's portable API uses those primitives to build
the rest.
"""

from __future__ import annotations

from typing import Protocol

from atlas_api.models import FeatureSet, QueryResult, Schema

# Concrete backends are imported lazily by `Atlas.open()` to keep
# their native deps (kuzu, terminus-client, etc.) optional.
from atlas_api.backends.kuzu import KuzuBackend

__all__ = ["StorageBackend", "KuzuBackend"]


class StorageBackend(Protocol):
    """Minimal contract every backend implements.

    `features` is a property — atlas inspects it lazily and clients
    use it for capability gating. `query` takes a language tag plus
    the raw query text; backends raise `ValueError` for unsupported
    languages. `schema` introspects the live DB or returns a
    pre-baked manifest, depending on backend semantics.
    """

    @property
    def name(self) -> str:
        ...

    @property
    def features(self) -> FeatureSet:
        ...

    def query(self, lang: str, text: str) -> QueryResult:
        ...

    def schema(self) -> Schema:
        ...
