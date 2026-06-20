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

from atlas_api import Atlas  # noqa: E402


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

    @app.get("/api/theorems")
    def list_theorems():
        r = _atlas().query(
            "cypher",
            f"""
            MATCH (d:Decl)
            WHERE d.atlas_kind IN [{_THEOREM_KINDS}]
            RETURN d.atlas_kind  AS atlas_kind,
                   d.atlas_number AS atlas_number,
                   d.atlas_title  AS name,
                   d.has_sorry    AS has_sorry,
                   d.file         AS file,
                   d.line_start   AS line_start
            ORDER BY d.atlas_number
            """,
        )
        return jsonify([dict(zip(r.columns, row)) for row in r.rows])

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
