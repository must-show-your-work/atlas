"""Flask app backing `atlas serve`.

Two responsibilities:
  - Mount the cartograph SPA's built dist at `/`. Default location
    is sibling repo `<atlas_root>/../cartograph/build/`; override via
    the `CARTOGRAPH_BUILD_DIR` environment variable. Adapter-static
    produces an SPA so unknown paths fall back to `index.html`.
  - Expose a small JSON API (`/api/theorems`, `/api/schema`,
    `/api/features`, `/api/query`) that wraps `atlas_api` so the SPA
    fetches from the same origin (no CORS plumbing).

This file used to host the legacy stdlib graph/TOC viewer plus a
SQLite annotation store (flags, line-flags, notes). Both are gone —
cartograph owns rendering and interaction, and annotations will come
back as a cartograph-native feature when they're needed again.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory

# Local scripts/ on sys.path so `from atlas_api import Atlas` resolves
# when this module is imported from atlas.py's lazy `import serve_app`.
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from atlas_api import Atlas, atlas_sort_key  # noqa: E402
from atlas_api.models import QueryResult  # noqa: E402


def _esc(s: str) -> str:
    """Quote a string for cypher single-quoted-string contexts.

    Used because we inline `{decl_name}` into queries instead of
    threading kuzu's $-param binding (which doesn't round-trip
    through `Atlas.query` cleanly in Phase 1). Escapes only the
    minimal set kuzu's parser cares about.
    """
    return s.replace("\\", "\\\\").replace("'", "\\'")


def _empty() -> QueryResult:
    return QueryResult(columns=[], rows=[], row_count=0)


# Commentary + Decl fields kuzu serializes as comma-joined strings —
# atlas's ingestion stores LIST<STRING> as a CSV blob. We split at the
# API boundary so JSON consumers get proper arrays.
_CSV_FIELDS: frozenset[str] = frozenset(
    {"tags", "aliases", "alias_refs", "axiom_deps", "extends_"}
)


def _split_csv(s: str | None) -> list[str]:
    """Kuzu CSV → list[str]. Trims whitespace, drops empties."""
    if not s:
        return []
    return [p.strip() for p in s.split(",") if p.strip()]


def _normalize_csv_fields(d: dict[str, object]) -> dict[str, object]:
    """Return a copy of `d` with `_CSV_FIELDS` split into list[str]."""
    out: dict[str, object] = dict(d)
    for k in _CSV_FIELDS:
        if k in out and isinstance(out[k], str):
            out[k] = _split_csv(out[k])
    return out


def _cartograph_build_dir(atlas_root: Path) -> Path:
    """Resolve the cartograph build dir.

    Honors `CARTOGRAPH_BUILD_DIR`. Default: sibling repo
    `<atlas_root>/../cartograph/build/`.
    """
    override = os.environ.get("CARTOGRAPH_BUILD_DIR")
    if override:
        return Path(override)
    return atlas_root.parent / "cartograph" / "build"


def _graph_db_path(project_root: Path) -> Path:
    """Where's the kuzu DB? Honors `ATLAS_BLUEPRINT_DIR`."""
    bp = os.environ.get("ATLAS_BLUEPRINT_DIR")
    if bp:
        return Path(bp) / "graph.kuzu"
    return project_root / "blueprint" / "graph.kuzu"


# Cypher fragment for the theorem-flavored decl kinds. Sorted by
# atlas_number so the list renders predictably.
_THEOREM_KINDS = (
    "'theorem', 'lemma', 'proposition', 'corollary', 'exercise'"
)


def create_app(atlas_root: Path, project_root: Path) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config["CARTOGRAPH_DIR"] = _cartograph_build_dir(atlas_root)
    app.config["DB_PATH"] = _graph_db_path(project_root)

    # One Atlas handle per process, opened lazily on first API hit.
    _atlas_ref: dict[str, Atlas] = {}

    def _atlas() -> Atlas:
        if "a" not in _atlas_ref:
            db_path = app.config["DB_PATH"]
            if not db_path.exists():
                abort(
                    503,
                    description=(
                        f"no kuzu DB at {db_path}. "
                        "Run `atlas dump --target <Module>` first."
                    ),
                )
            _atlas_ref["a"] = Atlas.open(db_path)
        return _atlas_ref["a"]

    # -------- API: graph data --------

    def _rows_as_dicts(r):
        return [dict(zip(r.columns, row)) for row in r.rows]

    @app.get("/api/decls")
    def list_decls():
        """All atlas-tagged decls, joined to their Commentary for the
        title row. Powers the TOC pane in cartograph.

        Sorted by `atlas_sort_key` so e.g. "5.10" follows "5.3" and
        sibling alternates ("5.3.a", "5.3.b") order correctly. CSV
        array fields (tags, aliases, …) are split to proper arrays.
        """
        r = _atlas().query(
            "cypher",
            """
            MATCH (c:Commentary)-[:COMMENTS_ON]->(d:Decl)
            WHERE c.target_kind <> 'external'
            RETURN c.target_kind   AS atlas_kind,
                   c.target_num    AS atlas_number,
                   c.display_name  AS display_name,
                   c.suppressed    AS suppressed,
                   c.tags          AS tags,
                   d.name          AS decl_name,
                   d.has_sorry     AS has_sorry,
                   d.file          AS file,
                   d.line_start    AS line_start
            """,
        )
        rows = [_normalize_csv_fields(d) for d in _rows_as_dicts(r)]
        rows.sort(key=lambda d: atlas_sort_key(str(d["atlas_number"])))
        return jsonify(rows)

    @app.get("/api/decl/<path:atlas_kind>/<path:atlas_number>")
    def get_decl(atlas_kind: str, atlas_number: str):
        """Full detail bundle for one atlas decl: Commentary fields,
        Decl fields, outgoing + incoming USES, ALTERNATE_OF, MEMBER_OF
        complexes. Powers the right pane in cartograph."""
        a = _atlas()

        # The Commentary + Decl join, in one pass. Params inlined via
        # `_esc` since `Atlas.query` is `(lang, text)` only in Phase 1
        # — kuzu's $-param binding lives on the raw driver and we
        # don't surface it through the API yet.
        head = a.query(
            "cypher",
            f"""
            MATCH (c:Commentary {{target_kind: '{_esc(atlas_kind)}', target_num: '{_esc(atlas_number)}'}})
            OPTIONAL MATCH (c)-[:COMMENTS_ON]->(d:Decl)
            RETURN c.id              AS id,
                   c.target_kind     AS atlas_kind,
                   c.target_num      AS atlas_number,
                   c.display_name    AS display_name,
                   c.preface         AS preface,
                   c.notes           AS notes,
                   c.page            AS page,
                   c.page_end        AS page_end,
                   c.tags            AS tags,
                   c.aliases         AS aliases,
                   c.alias_refs      AS alias_refs,
                   c.suppressed      AS suppressed,
                   d.name            AS decl_name,
                   d.kind            AS lean_kind,
                   d.namespace       AS namespace,
                   d.type_pp         AS type_pp,
                   d.file            AS file,
                   d.line_start      AS line_start,
                   d.line_end        AS line_end,
                   d.has_sorry       AS has_sorry,
                   d.is_proposition  AS is_proposition,
                   d.is_noncomputable AS is_noncomputable,
                   d.arity           AS arity,
                   d.head_symbol     AS head_symbol,
                   d.axiom_count     AS axiom_count,
                   d.axiom_deps      AS axiom_deps,
                   d.extends         AS extends_,
                   d.doc             AS doc
            """,
        )
        # kuzu's Python driver passes the bind dict positional;
        # use the conn directly via the backend for $-params support.
        rows = head.rows
        if not rows:
            abort(404, description=f"no decl for kind={atlas_kind} num={atlas_number}")
        d = dict(zip(head.columns, rows[0]))

        # Outgoing USES (cites).
        uses_out = a.query(
            "cypher",
            f"""
            MATCH (src:Decl {{name: '{_esc(d['decl_name'] or '')}'}})-[:USES]->(dst:Decl)
            RETURN dst.atlas_kind AS atlas_kind,
                   dst.atlas_number AS atlas_number,
                   dst.atlas_title  AS name,
                   dst.name         AS decl_name
            ORDER BY dst.atlas_number
            """,
        ) if d.get("decl_name") else _empty()

        # Incoming USES (cited-by).
        uses_in = a.query(
            "cypher",
            f"""
            MATCH (src:Decl)-[:USES]->(dst:Decl {{name: '{_esc(d['decl_name'] or '')}'}})
            RETURN src.atlas_kind AS atlas_kind,
                   src.atlas_number AS atlas_number,
                   src.atlas_title  AS name,
                   src.name         AS decl_name
            ORDER BY src.atlas_number
            """,
        ) if d.get("decl_name") else _empty()

        # ALTERNATE_OF — if this decl is an alternate, who's the canonical?
        alt_of = a.query(
            "cypher",
            f"""
            MATCH (c:Commentary {{target_kind: '{_esc(atlas_kind)}', target_num: '{_esc(atlas_number)}'}})
                  -[:ALTERNATE_OF]->(canon:Commentary)
            RETURN canon.target_kind AS atlas_kind,
                   canon.target_num  AS atlas_number,
                   canon.display_name AS name
            """,
        )

        # ALTERNATE_OF (incoming) — alternates of THIS decl.
        alts = a.query(
            "cypher",
            f"""
            MATCH (alt:Commentary)-[:ALTERNATE_OF]->(canon:Commentary {{target_kind: '{_esc(atlas_kind)}', target_num: '{_esc(atlas_number)}'}})
            RETURN alt.target_kind  AS atlas_kind,
                   alt.target_num   AS atlas_number,
                   alt.display_name AS name
            ORDER BY alt.target_num
            """,
        )

        # MEMBER_OF Complex.
        complexes = a.query(
            "cypher",
            f"""
            MATCH (:Commentary {{target_kind: '{_esc(atlas_kind)}', target_num: '{_esc(atlas_number)}'}})
                  -[:MEMBER_OF]->(cx:Complex)
            RETURN cx.name  AS name,
                   cx.level AS level
            ORDER BY cx.level, cx.name
            """,
        )

        return jsonify({
            **_normalize_csv_fields(d),
            "uses_out": _rows_as_dicts(uses_out),
            "uses_in":  _rows_as_dicts(uses_in),
            "alternate_of": _rows_as_dicts(alt_of),
            "alternates":   _rows_as_dicts(alts),
            "complexes":    _rows_as_dicts(complexes),
        })

    @app.get("/api/schema")
    def get_schema():
        return jsonify(_atlas().schema().model_dump())

    @app.get("/api/features")
    def get_features():
        return jsonify(_atlas().features.model_dump())

    @app.post("/api/query")
    def post_query():
        data = request.get_json(silent=True) or {}
        lang = data.get("lang", "cypher")
        text = data.get("text") or ""
        if not text:
            return jsonify({"error": "missing `text`"}), 400
        try:
            r = _atlas().query(lang, text)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        return jsonify(r.model_dump())

    # -------- Static: cartograph SPA --------

    @app.get("/")
    def index():
        cdir = app.config["CARTOGRAPH_DIR"]
        idx = cdir / "index.html"
        if not idx.is_file():
            return jsonify({
                "error": (
                    f"cartograph build not found at {cdir}. "
                    "Run `pnpm build` (or `npm run build`) in cartograph/, "
                    "or set CARTOGRAPH_BUILD_DIR."
                )
            }), 503
        return send_from_directory(cdir, "index.html")

    @app.get("/<path:path>")
    def spa(path: str):
        cdir = app.config["CARTOGRAPH_DIR"]
        # Reject path traversal attempts before touching the filesystem.
        if ".." in path.split("/"):
            abort(404)
        target = cdir / path
        if target.is_file():
            return send_from_directory(cdir, path)
        # SPA fallback — adapter-static handles client-side routing
        # from the prerendered index.html.
        idx = cdir / "index.html"
        if idx.is_file():
            return send_from_directory(cdir, "index.html")
        abort(404)

    return app


def serve(atlas_root: Path, project_root: Path, host: str, port: int) -> int:
    app = create_app(atlas_root, project_root)
    cdir = app.config["CARTOGRAPH_DIR"]
    db = app.config["DB_PATH"]
    print(f"[atlas serve] atlas package:    {atlas_root}", file=sys.stderr)
    print(f"[atlas serve] project root:     {project_root}", file=sys.stderr)
    print(f"[atlas serve] cartograph dist:  {cdir}", file=sys.stderr)
    print(f"[atlas serve] graph DB:         {db}", file=sys.stderr)
    print(f"[atlas serve] listening on:     http://{host}:{port}/", file=sys.stderr)
    if not (cdir / "index.html").is_file():
        print(
            f"[atlas serve] WARN: no cartograph build at {cdir} — "
            "run `pnpm build` in cartograph/",
            file=sys.stderr,
        )
    if not db.exists():
        print(
            f"[atlas serve] WARN: no kuzu DB at {db} — "
            "run `atlas dump --target <Module>`",
            file=sys.stderr,
        )
    if host == "0.0.0.0":
        print(
            f"[atlas serve] open externally:   "
            f"sudo nixos-firewall-tool open tcp {port}",
            file=sys.stderr,
        )
    print("[atlas serve] Ctrl-C to stop", file=sys.stderr)
    try:
        app.run(host=host, port=port, threaded=True, use_reloader=False)
    except OSError as e:
        print(f"[atlas serve] failed to bind {host}:{port}: {e}", file=sys.stderr)
        return 1
    return 0
