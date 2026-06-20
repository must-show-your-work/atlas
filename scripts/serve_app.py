"""Flask app backing `atlas serve`.

One responsibility now: serve the cartograph SPA + its static assets.

The old `/api/*` JSON surface is gone. cartograph reads its data
straight out of a precompiled `.lbug` file (built offline by
`compass ingest`) loaded into the browser via wasm — no server-side
graph engine, no API round-trips. atlas just hosts files.

Default cartograph dist location: `<atlas_root>/../cartograph/build/`.
Override via `CARTOGRAPH_BUILD_DIR` environment variable.

This file used to host:
  - The legacy stdlib graph/TOC viewer (replaced by cartograph)
  - A SQLite annotation store (flags, line-flags, notes — will return
    as a cartograph-native feature when needed)
  - A JSON `/api/*` surface wrapping atlas_api (kuzu queries —
    replaced by compass-wasm in the browser)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from flask import Flask, abort, jsonify, send_from_directory


def _cartograph_build_dir(atlas_root: Path) -> Path:
    """Resolve the cartograph build dir.

    Honors `CARTOGRAPH_BUILD_DIR`. Default: sibling repo
    `<atlas_root>/../cartograph/build/`.
    """
    override = os.environ.get("CARTOGRAPH_BUILD_DIR")
    if override:
        return Path(override)
    return atlas_root.parent / "cartograph" / "build"


def create_app(atlas_root: Path, blueprint_dir: Path) -> Flask:
    """Build the Flask app.

    `blueprint_dir` is the consumer-project's blueprint/ directory; the
    `<blueprint>/atlas.lbug` artifact (produced by `atlas ingest`) is
    served at `/atlas.lbug` so cartograph can fetch it as a static
    asset.
    """
    app = Flask(__name__, static_folder=None)
    app.config["CARTOGRAPH_DIR"] = _cartograph_build_dir(atlas_root)
    app.config["BLUEPRINT_DIR"] = blueprint_dir

    @app.get("/atlas.lbug")
    def atlas_lbug():
        bp = app.config["BLUEPRINT_DIR"]
        lbug = bp / "atlas.lbug"
        if not lbug.is_file():
            return jsonify({
                "error": (
                    f"no atlas.lbug at {lbug}. "
                    "Run `atlas serve --refresh` or `atlas ingest` first."
                )
            }), 503
        return send_from_directory(bp, "atlas.lbug")

    @app.get("/")
    def index():
        cdir = app.config["CARTOGRAPH_DIR"]
        idx = cdir / "index.html"
        if not idx.is_file():
            return jsonify({
                "error": (
                    f"cartograph build not found at {cdir}. "
                    "Run `npm run build` in cartograph/, "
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


def serve(atlas_root: Path, blueprint_dir: Path, host: str, port: int) -> int:
    app = create_app(atlas_root, blueprint_dir)
    cdir = app.config["CARTOGRAPH_DIR"]
    bp = app.config["BLUEPRINT_DIR"]
    print(f"[atlas serve] atlas package:    {atlas_root}", file=sys.stderr)
    print(f"[atlas serve] cartograph dist:  {cdir}", file=sys.stderr)
    print(f"[atlas serve] blueprint:        {bp}", file=sys.stderr)
    print(f"[atlas serve] atlas.lbug:       {bp / 'atlas.lbug'}", file=sys.stderr)
    print(f"[atlas serve] listening on:     http://{host}:{port}/", file=sys.stderr)
    if not (cdir / "index.html").is_file():
        print(
            f"[atlas serve] WARN: no cartograph build at {cdir} — "
            "run `npm run build` in cartograph/",
            file=sys.stderr,
        )
    if not (bp / "atlas.lbug").is_file():
        print(
            f"[atlas serve] WARN: no atlas.lbug at {bp / 'atlas.lbug'} — "
            "cartograph will fail to load. Run `atlas serve --refresh`.",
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
