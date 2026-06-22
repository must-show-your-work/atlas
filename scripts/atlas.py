#!/usr/bin/env python3
"""atlas CLI.

Single entry point for the Atlas tooling: dump, import, serve, query,
inspect, check, db ops. Each subcommand is a thin orchestration layer
around the Lake exe / Python helper / kuzu commands that already exist
in scripts/.

Designed to be invoked either as:
  - `./atlas <verb> [args...]`           (via bin/atlas symlink in cwd)
  - `lake exe atlas <verb> [args...]`    (if/when the Lean wrapper lands)
  - `python3 scripts/atlas.py <verb>`    (direct, in the atlas repo)

CWD is treated as the consumer-project root: `atlas dump` writes
dumps under `<cwd>/blueprint/`, `atlas serve` serves files relative
to cwd, etc. The atlas-repo path is resolved separately (from this
script's location) for finding internal helpers.

This file is a SKELETON — most subcommands are stubbed. As they're
implemented, each will inherit reasonable defaults from environment
variables (`ATLAS_TARGET_MODULE`, `ATLAS_BLUEPRINT_DIR`, etc.).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


# ---- Paths -----------------------------------------------------------------

# Atlas-package root, resolved from this script's location.
ATLAS_ROOT = Path(__file__).resolve().parent.parent
# Consumer-project root = cwd at invocation. Configurable via env.
PROJECT_ROOT = Path(os.environ.get("ATLAS_PROJECT_ROOT", os.getcwd()))
# Default blueprint dir under the consumer project.
BLUEPRINT_DIR = Path(os.environ.get(
    "ATLAS_BLUEPRINT_DIR", str(PROJECT_ROOT / "blueprint")))
# Default target module to dump. Override per-invocation via --target.
DEFAULT_TARGET = os.environ.get("ATLAS_TARGET_MODULE", "")


def _blueprint_dir() -> Path:
    """Resolve `BLUEPRINT_DIR` at call time so in-process callers can
    flip the env var per invocation without re-importing this module.

    Subprocess callers see the same value as the module-level
    `BLUEPRINT_DIR` constant (resolved once at import time, which is
    fine — each subprocess re-imports). In-process callers (test
    fixtures, embedded uses) call this helper instead to pick up the
    current `ATLAS_BLUEPRINT_DIR` value.
    """
    val = os.environ.get("ATLAS_BLUEPRINT_DIR")
    return Path(val) if val else BLUEPRINT_DIR


def _compass_bin() -> Path | None:
    """Locate the compass CLI binary.

    Resolution order:
      1. `COMPASS_BIN` env var.
      2. `$PATH` (shutil.which).
      3. Sibling-repo cargo target: `<atlas>/../compass/target/release/compass`.
      4. Sibling-repo debug target: `<atlas>/../compass/target/debug/compass`.

    Returns None if no compass binary is found.
    """
    override = os.environ.get("COMPASS_BIN")
    if override:
        p = Path(override)
        return p if p.is_file() else None

    import shutil
    found = shutil.which("compass")
    if found:
        return Path(found)

    compass_root = ATLAS_ROOT.parent / "compass"
    for candidate in (
        compass_root / "target" / "release" / "compass",
        compass_root / "target" / "debug" / "compass",
    ):
        if candidate.is_file():
            return candidate
    return None


# ---- Helpers ---------------------------------------------------------------

def stub(verb: str, args: argparse.Namespace) -> int:
    """Placeholder implementation."""
    print(f"[atlas {verb}] stub — args={vars(args)}", file=sys.stderr)
    print(f"[atlas {verb}] atlas_root={ATLAS_ROOT}", file=sys.stderr)
    print(f"[atlas {verb}] project_root={PROJECT_ROOT}", file=sys.stderr)
    return 0


def run(cmd: list[str], **kwargs: Any) -> int:
    """subprocess.run with reasonable defaults; returns exit code."""
    print(f"[atlas] $ {' '.join(cmd)}", file=sys.stderr)
    return subprocess.run(cmd, **kwargs).returncode


# ---- Subcommands -----------------------------------------------------------

def cmd_dump(args: argparse.Namespace) -> int:
    """Strip-mine a Lean target into atlas's JSON dump artifacts.

    Runs the full dump pipeline against `--target <Module>`:

      1. `lake build`                       — compile the target
      2. `lake exe dumpdecls <target>`      — atlas-tagged decls,
                                              inline markers, commentary
      3. `lake exe dumpimports <target>`    — module table + imports
      4. `lake exe dumptactics`             — per-decl tactic
                                              occurrences + highlighted
                                              source (unless --no-tactics)

    Produces `<blueprint>/decls.json`, `commentary.json`, `modules.json`,
    `tactics.json`, `markers.json`, `highlighted.json` — the JSON wire
    format consumed by `atlas ingest`.

    Subprocesses inherit `ATLAS_TARGET_MODULE` and `ATLAS_BLUEPRINT_DIR`
    so the Lean dumpers agree on the target and output paths.

    --target <module> selects the Lean root (e.g. `HighTide`,
    `Geometry`, `Mereology`). Defaults to `ATLAS_TARGET_MODULE`.

    --no-tactics skips the SubVerso-driven `dumptactics` pass, which
    re-elaborates each module from scratch and tends to OOM on
    Mathlib-heavy targets. Useful for fast CI loops; production
    sweeps should leave it on.
    """
    # Read `ATLAS_TARGET_MODULE` at call time so in-process callers
    # can set the env var per invocation. Subprocess callers see the
    # import-time `DEFAULT_TARGET` since their interpreter is fresh.
    target = args.target or os.environ.get("ATLAS_TARGET_MODULE", DEFAULT_TARGET)
    if not target:
        print(
            "[atlas dump] no target module given. Pass --target <Module> "
            "or set ATLAS_TARGET_MODULE.",
            file=sys.stderr,
        )
        return 2

    cwd = Path.cwd()
    bp = _blueprint_dir()
    bp.mkdir(parents=True, exist_ok=True)

    # Subprocess env: the Lean dumpers read these via `IO.getEnv`;
    # Python ingest reads `ATLAS_BLUEPRINT_DIR` too.
    sub_env = {
        **os.environ,
        "ATLAS_TARGET_MODULE": target,
        "ATLAS_BLUEPRINT_DIR": str(bp),
    }

    def _run_sub(cmd: list[str], label: str) -> int:
        print(f"[atlas] $ {' '.join(cmd)}", file=sys.stderr)
        rc = subprocess.run(cmd, cwd=cwd, env=sub_env).returncode
        if rc != 0:
            print(f"[atlas dump] {label} failed (rc={rc})", file=sys.stderr)
        return rc

    # 1. Build the consumer's lake project so Atlas + target + Lean
    # dumpers are compiled.
    rc = _run_sub(["lake", "build"], "lake build")
    if rc != 0:
        return rc

    # 2. Atlas-tagged decls + inline markers + commentary blocks.
    # `dumpdecls` writes `commentary.json` itself, subsuming the old
    # `.atlas/Dump.lean` sidecar path.
    rc = _run_sub(["lake", "exe", "dumpdecls", target], "dumpdecls")
    if rc != 0:
        return rc

    # 3. Module table + import edges.
    rc = _run_sub(["lake", "exe", "dumpimports", target], "dumpimports")
    if rc != 0:
        return rc

    # 4. Per-decl tactic occurrences + highlighted source HTML. Slow
    # (SubVerso re-elaborates each module); gate via --no-tactics for
    # fast iteration. With no positional arg, `dumptactics` uses
    # `ATLAS_TARGET_MODULE`.
    if not args.no_tactics:
        rc = _run_sub(["lake", "exe", "dumptactics"], "dumptactics")
        if rc != 0:
            return rc
    else:
        # Placeholder so ingest doesn't bail on missing tactics.json.
        tactics_json = bp / "tactics.json"
        if not tactics_json.exists():
            tactics_json.write_text("[]")

    print(
        f"[atlas dump] target={target} → JSON dumps written to {bp}",
        file=sys.stderr,
    )
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    """Read atlas's JSON dumps + produce a Ladybug graph DB.

    Shells out to the compass CLI (Rust binary) which reads
    `<blueprint>/decls.json` + `commentary.json` and writes
    `<blueprint>/atlas.lbug`. The .lbug is what cartograph loads
    via compass-wasm in the browser.

    `--blueprint <dir>` overrides the default `<project>/blueprint/`.
    """
    bp = Path(args.blueprint) if args.blueprint else _blueprint_dir()
    if not bp.is_dir():
        print(
            f"[atlas ingest] no blueprint dir at {bp} — run `atlas dump` first.",
            file=sys.stderr,
        )
        return 2
    decls = bp / "decls.json"
    if not decls.is_file():
        print(
            f"[atlas ingest] no decls.json at {decls} — run `atlas dump` first.",
            file=sys.stderr,
        )
        return 2

    compass = _compass_bin()
    if compass is None:
        print(
            "[atlas ingest] compass binary not found. Build it via\n"
            "    cd <workspace>/compass && cargo build --release -p compass-native\n"
            "or set COMPASS_BIN=<path-to-compass>.",
            file=sys.stderr,
        )
        return 2

    out = bp / "atlas.lbug"
    # Compass overwrites the output if it exists. Pre-deletion is a
    # belt-and-braces — sidesteps any "file is locked" surprises if a
    # previous run died mid-write.
    if out.exists():
        if out.is_dir():
            import shutil
            shutil.rmtree(out)
        else:
            out.unlink()

    rc = run([str(compass), "ingest", str(bp), "-o", str(out)])
    if rc != 0:
        print(f"[atlas ingest] compass exited with rc={rc}", file=sys.stderr)
        return rc
    print(f"[atlas ingest] wrote {out}", file=sys.stderr)
    return 0


def _compass_root() -> Path | None:
    """Sibling-repo compass directory. None if missing."""
    p = ATLAS_ROOT.parent / "compass"
    return p if p.is_dir() else None


def _cartograph_root() -> Path | None:
    """Sibling-repo cartograph directory. None if missing."""
    p = ATLAS_ROOT.parent / "cartograph"
    return p if p.is_dir() else None


def _shed_root() -> Path | None:
    """Sibling-repo shed directory (the workspace-wide devshell). None if missing.

    Shed's flake pins `nodejs`, so we re-enter shed's devshell when
    npm isn't on PATH (cartograph has no flake of its own).
    """
    p = ATLAS_ROOT.parent / "shed"
    return p if p.is_dir() and (p / "flake.nix").is_file() else None


# Cargo + wasm-bindgen-cli must be on PATH. The compass devshell pins
# them; running outside that devshell may fail.
def _shell(cmd: list[str], cwd: Path | None = None) -> int:
    """Like `run` but with cwd support."""
    print(f"[atlas] $ {' '.join(cmd)}", file=sys.stderr)
    return subprocess.run(cmd, cwd=cwd).returncode


def _nix_shell(
    cmd: list[str],
    devshell_dir: Path,
    cwd: Path | None = None,
) -> int:
    """Run a command under `nix develop <devshell_dir> -c`.

    Used for the Rust toolchain (cargo, wasm-bindgen): when atlas is
    invoked from its own devshell, cargo isn't on PATH, so we re-enter
    the compass devshell for those stages.
    """
    wrapped = ["nix", "develop", str(devshell_dir), "-c", *cmd]
    print(f"[atlas] $ (nix develop {devshell_dir}) {' '.join(cmd)}", file=sys.stderr)
    return subprocess.run(wrapped, cwd=cwd).returncode


import shutil as _shutil_for_which


def _has_on_path(prog: str) -> bool:
    return _shutil_for_which.which(prog) is not None


def cmd_clean(args: argparse.Namespace) -> int:
    """Wipe ephemeral build/cache artifacts.

    Like `make clean`: removes the JSON dumps, the .lbug, the
    cartograph SPA build output, and the compass-wasm browser pkg
    build artifacts. Leaves `package.json`s, `node_modules/`, and
    `target/` untouched (those are expensive to rebuild).

    Idempotent — safe to run on a fresh workspace.
    """
    import shutil
    del args  # no args today
    bp = _blueprint_dir()
    paths_removed = 0

    def _rm(p: Path) -> None:
        nonlocal paths_removed
        if not p.exists():
            return
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
        paths_removed += 1
        print(f"[atlas clean] removed {p}", file=sys.stderr)

    # JSON dumps + .lbug under blueprint/.
    for name in [
        "atlas.lbug",
        "decls.json",
        "commentary.json",
        "modules.json",
        "tactics.json",
        "markers.json",
        "highlighted.json",
        "highlighted-cache",
        "graph.kuzu",
    ]:
        _rm(bp / name)

    # Cartograph SPA build output + Vite's pre-bundle / module cache.
    # Vite caches wasm and node-modules-shaped deps in `node_modules/.vite`
    # aggressively; full reload doesn't always invalidate them. A stale
    # cache here can make a freshly rebuilt compass-wasm look identical
    # to the old one to the dev server, causing browser-side hangs on
    # methods whose signature changed. Wipe it on `atlas clean`.
    cart = _cartograph_root()
    if cart is not None:
        _rm(cart / "build")
        _rm(cart / "node_modules" / ".vite")
        _rm(cart / ".svelte-kit")

    # Compass-wasm pkg-browser build artifacts (keep package.json).
    cw = _compass_root()
    if cw is not None:
        pkg = cw / "crates" / "compass-wasm" / "pkg-browser"
        if pkg.is_dir():
            for child in pkg.iterdir():
                if child.name == "package.json":
                    continue
                _rm(child)

    print(f"[atlas clean] {paths_removed} paths removed", file=sys.stderr)
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    """Rebuild everything downstream of the Lean source.

    Like `make` + `make install`: runs the full pipeline so the
    served SPA matches the current source state. Five stages,
    each shells out:

      1. atlas dump      — Lean → JSON
      2. atlas ingest    — JSON → atlas.lbug
      3. compass-wasm browser build (cargo --features browser)
      4. wasm-bindgen --target web → compass/crates/compass-wasm/pkg-browser/
      5. cartograph: npm install + npm run build

    Stages 3–5 require the sibling-repo layout (`<workspace>/{atlas,
    compass,cartograph}`) and the compass devshell on PATH. Missing
    siblings cause early-exit with a clear error.
    """
    cw = _compass_root()
    cart = _cartograph_root()
    if cw is None:
        print(
            f"[atlas build] no compass at {ATLAS_ROOT.parent / 'compass'} — "
            "can't rebuild the wasm bridge.",
            file=sys.stderr,
        )
        return 2
    if cart is None:
        print(
            f"[atlas build] no cartograph at {ATLAS_ROOT.parent / 'cartograph'} — "
            "can't rebuild the SPA.",
            file=sys.stderr,
        )
        return 2

    # 1. Dump.
    dump_args = argparse.Namespace(
        target=args.target,
        no_tactics=args.no_tactics,
        sha=None,
        watch=False,
    )
    rc = cmd_dump(dump_args)
    if rc != 0:
        return rc

    # 2. Ingest.
    ingest_args = argparse.Namespace(blueprint=None)
    rc = cmd_ingest(ingest_args)
    if rc != 0:
        return rc

    # 3. compass-wasm browser cargo build. If cargo isn't on PATH,
    # re-enter the compass devshell.
    cargo_cmd = [
        "cargo",
        "build",
        "-p",
        "compass-wasm",
        "--release",
        "--target",
        "wasm32-unknown-unknown",
        "--features",
        "browser",
    ]
    rc = (
        _shell(cargo_cmd, cwd=cw)
        if _has_on_path("cargo")
        else _nix_shell(cargo_cmd, devshell_dir=cw, cwd=cw)
    )
    if rc != 0:
        print("[atlas build] compass-wasm cargo build failed", file=sys.stderr)
        return rc

    # 4. wasm-bindgen → pkg-browser/.
    pkg = cw / "crates" / "compass-wasm" / "pkg-browser"
    wasm_in = cw / "target" / "wasm32-unknown-unknown" / "release" / "compass_wasm.wasm"
    # Clean stale generated files (preserve package.json).
    for child in list(pkg.iterdir()) if pkg.is_dir() else []:
        if child.name == "package.json":
            continue
        if child.is_dir():
            import shutil
            shutil.rmtree(child)
        else:
            child.unlink()
    pkg.mkdir(parents=True, exist_ok=True)
    bindgen_cmd = [
        "wasm-bindgen",
        str(wasm_in),
        "--out-dir",
        str(pkg),
        "--target",
        "web",
        "--typescript",
    ]
    rc = (
        _shell(bindgen_cmd, cwd=cw)
        if _has_on_path("wasm-bindgen")
        else _nix_shell(bindgen_cmd, devshell_dir=cw, cwd=cw)
    )
    if rc != 0:
        print("[atlas build] wasm-bindgen failed", file=sys.stderr)
        return rc

    # 5. cartograph: npm install + npm run build. Cartograph has no
    # flake of its own — if npm isn't on PATH, fall back to shed's
    # devshell, which pins nodejs.
    def _run_npm(cmd: list[str]) -> int:
        if _has_on_path("npm"):
            return _shell(cmd, cwd=cart)
        shed = _shed_root()
        if shed is None:
            print(
                "[atlas build] npm not on PATH and no shed flake at "
                f"{ATLAS_ROOT.parent / 'shed'} — can't run cartograph build.",
                file=sys.stderr,
            )
            return 2
        return _nix_shell(cmd, devshell_dir=shed, cwd=cart)

    rc = _run_npm(["npm", "install"])
    if rc != 0:
        print("[atlas build] cartograph npm install failed", file=sys.stderr)
        return rc
    rc = _run_npm(["npm", "run", "build"])
    if rc != 0:
        print("[atlas build] cartograph npm run build failed", file=sys.stderr)
        return rc

    print("[atlas build] full pipeline complete.", file=sys.stderr)
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    """Add a previously-produced dump (JSON or directory) to the kuzu DB.

    Useful for SHA-connected history: import an old dump alongside the
    current one and let the viewer diff. With no args, imports the
    current `<project>/blueprint/`.
    """
    return stub("import", args)


def cmd_serve(args: argparse.Namespace) -> int:
    """Serve the cartograph SPA over HTTP.

    One-stop-shop: if `<blueprint>/atlas.lbug` is missing, runs
    `atlas dump` then `atlas ingest` automatically. `--refresh` is
    the equivalent of `make clean && make && make install`: runs
    `atlas clean` then `atlas build` (full dump + ingest + compass-wasm
    rebuild + cartograph rebuild) before serving.

    Hosts the cartograph build (`<atlas_root>/../cartograph/build/`,
    override with `CARTOGRAPH_BUILD_DIR`); cartograph reads its data
    from `<blueprint>/atlas.lbug` via compass-wasm.

    Listens on `0.0.0.0:<port>` by default so the server is reachable
    from other hosts on the LAN once the local firewall is opened:

        sudo nixos-firewall-tool open tcp 8765

    Set `--host 127.0.0.1` to bind loopback-only.
    """
    bp = _blueprint_dir()
    lbug = bp / "atlas.lbug"

    if args.refresh:
        # Full rebuild path: clean + build (dump + ingest + wasm +
        # cartograph). Like `make clean; make; make install`.
        print("[atlas serve] --refresh: clean + build", file=sys.stderr)
        rc = cmd_clean(argparse.Namespace())
        if rc != 0:
            return rc
        build_args = argparse.Namespace(
            target=args.target,
            no_tactics=args.no_tactics,
        )
        rc = cmd_build(build_args)
        if rc != 0:
            print("[atlas serve] build failed; aborting", file=sys.stderr)
            return rc
    elif not lbug.exists():
        # First-run path: just dump + ingest to land a .lbug. Don't
        # touch the cartograph build (assume it already exists from
        # an earlier `atlas build`).
        print(
            f"[atlas serve] no atlas.lbug at {lbug} — running dump + ingest",
            file=sys.stderr,
        )
        if not args.no_dump:
            dump_args = argparse.Namespace(
                target=args.target,
                no_tactics=args.no_tactics,
                sha=None,
                watch=False,
            )
            rc = cmd_dump(dump_args)
            if rc != 0:
                print("[atlas serve] dump failed; aborting", file=sys.stderr)
                return rc

        ingest_args = argparse.Namespace(blueprint=str(bp))
        rc = cmd_ingest(ingest_args)
        if rc != 0:
            print("[atlas serve] ingest failed; aborting", file=sys.stderr)
            return rc

    # Lazy import so non-serve subcommands don't pay Flask startup cost.
    sys.path.insert(0, str(Path(__file__).resolve().parent))  # pragma: no mutate
    from serve_app import serve as _serve
    return _serve(ATLAS_ROOT, bp, args.host, args.port)


# Module-level cache so repeat in-process calls (test fixture,
# embedded use) reuse one Database handle. Without this kuzu would
# acquire the file lock on the first open and reject subsequent opens
# in the SAME process — and Python's GC isn't deterministic enough
# to release between calls. Keyed by `(blueprint_path, read_only)`
# so a switch in either invalidates the cache cleanly.
_DB_CACHE: dict = {}


def _open_db():
    """Open the kuzu DB at <BLUEPRINT_DIR>/graph.kuzu, exit if not present.

    Cached per `(blueprint_path, read_only)` — subsequent calls in the
    same process get the same `(db, conn)` pair back. Subprocess
    callers see no cache (fresh interpreter per call); the cache is
    a no-op for them.
    """
    import kuzu
    db_path = _blueprint_dir() / "graph.kuzu"
    if not db_path.exists():
        print(f"[atlas] no kuzu DB at {db_path}. "
              f"Run `atlas dump --target <Module>` first.", file=sys.stderr)
        sys.exit(1)
    key = (str(db_path), True)  # pragma: no mutate
    cached = _DB_CACHE.get(key)
    if cached is not None:
        return cached
    # `read_only=True` lets multiple processes open the same DB
    # concurrently (pytest-xdist + cosmic-ray parallel). All atlas
    # CLI verbs except `dump` / `import` are read-only.
    db = kuzu.Database(str(db_path), read_only=True)
    pair = (db, kuzu.Connection(db))
    _DB_CACHE[key] = pair
    return pair


def _print_query_results(rs: object) -> int:
    """Print a kuzu QueryResult as plain rows. Returns the row count.
    Header is the column names taken from the result's schema."""
    cols = rs.get_column_names()
    print("  ".join(cols))
    print("  ".join("-" * max(len(c), 4) for c in cols))
    n = 0
    while rs.has_next():
        row = rs.get_next()
        print("  ".join(str(v) for v in row))
        n += 1
    return n


def cmd_query(args: argparse.Namespace) -> int:
    """Run an ad-hoc Cypher query against the kuzu DB.

    `atlas query "MATCH (n) RETURN count(*)"`
    `atlas query @<file>`  — read query from file
    """
    cypher = args.cypher
    if cypher.startswith("@"):
        p = Path(cypher[1:])
        if not p.exists():
            print(f"[atlas query] file not found: {p}", file=sys.stderr)
            return 1
        cypher = p.read_text()
    _db, conn = _open_db()
    try:
        rs = conn.execute(cypher)
    except RuntimeError as e:
        print(f"[atlas query] kuzu error: {e}", file=sys.stderr)
        return 1
    _print_query_results(rs)
    return 0


def cmd_q(args: argparse.Namespace) -> int:
    """Run a bundled query from atlas/scripts/queries/<name>.cypher.

    `atlas q sorry_blocked`
    `atlas q --list`        — list bundled queries
    """
    queries_dir = ATLAS_ROOT / "scripts" / "queries"
    if args.list or not args.name:
        if not queries_dir.is_dir():
            print(f"[atlas q] no queries dir at {queries_dir}", file=sys.stderr)
            return 1
        print("Bundled queries:")
        for f in sorted(queries_dir.glob("*.cypher")):
            print(f"  {f.stem}")
        return 0
    target = queries_dir / f"{args.name}.cypher"
    if not target.exists():
        print(f"[atlas q] no bundled query named `{args.name}` "
              f"(looked at {target}). Try `atlas q --list`.", file=sys.stderr)
        return 1
    cypher = target.read_text()
    _db, conn = _open_db()
    try:
        rs = conn.execute(cypher)
    except RuntimeError as e:
        print(f"[atlas q {args.name}] kuzu error: {e}", file=sys.stderr)
        return 1
    _print_query_results(rs)
    return 0


def cmd_refs(args: argparse.Namespace) -> int:
    """First-order references for a Lean ident.

    `atlas refs Equiv.Perm`          — outgoing only (what does X use?)
    `atlas refs Equiv --incoming`    — incoming only (what uses X?)
    `atlas refs Equiv.Perm --both`   — both directions

    Looks up REFERENCES edges between Commentary nodes (v2 external
    targets) AND USES edges between Decl nodes (atlas-tagged decls).
    The two are surfaced together so the user gets a single answer
    regardless of whether the target is a tagged external or an
    atlas-tagged internal decl.
    """
    ident = args.ident
    _db, conn = _open_db()
    # Use `in` against an explicit tuple rather than `!=` against the
    # other value so cosmic-ray's `<=` / `is not` operator swaps
    # surface as killable distinctions (a `<=` against a tuple is a
    # TypeError; `is not` against a freshly-built tuple flips).
    direction_out = args.direction in ("outgoing", "both")
    direction_in = args.direction in ("incoming", "both")

    def fetch(query: str, **params: Any) -> list[tuple]:
        try:
            rs = conn.execute(query, params)
        except RuntimeError as e:
            print(f"[atlas refs] kuzu error: {e}", file=sys.stderr)
            sys.exit(1)
        out = []
        while rs.has_next():
            out.append(tuple(rs.get_next()))
        return out

    found_any = False
    # Commentary → Commentary (REFERENCES) outgoing
    if direction_out:
        rows = fetch(
            "MATCH (s:Commentary)-[:REFERENCES]->(d:Commentary) "
            "WHERE s.id = $id OR s.external_target = $id "
            "RETURN d.id, d.external_target",
            id=ident,
        )
        if rows:
            found_any = True
            print(f"=== {ident} → (outgoing REFERENCES) ===")
            for (did, dext) in rows:
                print(f"  {did}" + (f"  ({dext})" if dext and dext != did else ""))
            print()
    # Commentary → Commentary (REFERENCES) incoming
    if direction_in:
        rows = fetch(
            "MATCH (s:Commentary)-[:REFERENCES]->(d:Commentary) "
            "WHERE d.id = $id OR d.external_target = $id "
            "RETURN s.id, s.external_target",
            id=ident,
        )
        if rows:
            found_any = True
            print(f"=== {ident} ← (incoming REFERENCES) ===")
            for (sid, sext) in rows:
                print(f"  {sid}" + (f"  ({sext})" if sext and sext != sid else ""))
            print()
    # Decl → Decl (USES) outgoing
    if direction_out:
        rows = fetch(
            "MATCH (s:Decl {name: $id})-[:USES]->(d:Decl) RETURN d.name",
            id=ident,
        )
        if rows:
            found_any = True
            print(f"=== {ident} → (outgoing USES, Decl→Decl) ===")
            for (dn,) in rows:
                print(f"  {dn}")
            print()
    # Decl → Decl (USES) incoming
    if direction_in:
        rows = fetch(
            "MATCH (s:Decl)-[:USES]->(d:Decl {name: $id}) RETURN s.name",
            id=ident,
        )
        if rows:
            found_any = True
            print(f"=== {ident} ← (incoming USES, Decl→Decl) ===")
            for (sn,) in rows:
                print(f"  {sn}")
            print()

    if not found_any:
        print(f"[atlas refs] no references found for `{ident}`. "
              f"Verify the ident is correct (case-sensitive) and that "
              f"the target has at least one tagged neighbor.",
              file=sys.stderr)
        return 1
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    """Print one node's metadata from the kuzu DB.

    Accepts either:
      `atlas show <Lean.Ident>`       — v2 commentary external_target
                                        or a Decl.name lookup
      `atlas show <kind> <num>`       — v1 atlas-tagged decl by kind+num

    Looks up a Commentary node first (by id = either the Lean name or
    `<kind>/<num>`), then falls back to the Decl table. Prints whatever
    matches.
    """
    db_path = _blueprint_dir() / "graph.kuzu"
    if not db_path.exists():
        print(
            f"[atlas show] no kuzu DB at {db_path}. "
            f"Run `atlas dump --target <Module>` first.",
            file=sys.stderr,
        )
        return 1

    # Parse positional args. argparse gives args.target as a list.
    targets: list[str] = args.target or []
    # Defensive: argparse `nargs="+"` on `target` already exits 2 with
    # its own usage error before we reach this branch, so this block is
    # dead — kept for direct in-process callers. pragma'd: cosmic-ray
    # mutations on the dead `return 2` and `len() == 1/2` boundaries
    # are unreachable.
    if not targets:
        print("[atlas show] missing positional argument(s)", file=sys.stderr)
        return 2  # pragma: no mutate

    if len(targets) == 1:  # pragma: no mutate
        # Inside this branch, len(targets) is exactly 1, so targets[0]
        # and targets[-1] return the same element. NumberReplacer
        # mutations 0 → -1 are equivalent in this domain. Pragma'd.
        ident = targets[0]  # pragma: no mutate
        lookup_id = ident
        lookup_decl_name = ident
    elif len(targets) == 2:  # pragma: no mutate
        kind, num = targets
        ident = f"{kind} {num}"
        lookup_id = f"{kind}/{num}"
        # For two-arg form, decl name isn't directly the id; skip decl
        # lookup unless the user passes a single arg.
        lookup_decl_name = None
    else:
        print(
            f"[atlas show] expected 1 or 2 positional arguments, got {len(targets)}",
            file=sys.stderr,
        )
        return 2

    _db, conn = _open_db()

    # Try Commentary node first.
    rs = conn.execute(
        """
        MATCH (c:Commentary)
        WHERE c.id = $lid OR c.external_target = $lid
        RETURN c.id, c.target_kind, c.target_num, c.external_target,
               c.decl, c.page, c.page_end, c.display_name,
               c.preface, c.notes, c.tags, c.aliases, c.alias_refs,
               c.suppressed
        """,
        {"lid": lookup_id},
    )
    found_any = False
    while rs.has_next():
        found_any = True
        row = rs.get_next()
        (cid, tk, tn, ext, decl, pg, pg_end, name,
         preface, notes, tags, aliases, alias_refs, suppressed) = row
        print(f"=== Commentary: {cid} ===")
        print(f"  target_kind     : {tk or '(none)'}")
        print(f"  target_num      : {tn or '(none)'}")
        print(f"  external_target : {ext or '(none)'}")
        print(f"  decl            : {decl or '(none)'}")
        if pg:
            print(f"  page            : {pg}" + (f"–{pg_end}" if pg_end else ""))
        if name:
            print(f"  display_name    : {name}")
        if preface:
            print(f"  preface         : {preface}")
        if notes:
            print(f"  notes           : {notes}")
        if tags:
            print(f"  tags            : {tags}")
        if aliases:
            print(f"  aliases         : {aliases}")
        if alias_refs:
            print(f"  alias_refs      : {alias_refs}")
        if suppressed:
            print(f"  suppressed      : True")
        print()

    # #141 Phase 5: Complex lookup. Single-arg form only — the name is
    # the prefix string (e.g. "1.2.B"). When found, list the complex's
    # level, its parent (if any), its child complexes, and the
    # commentary decls that are direct members.
    if lookup_decl_name:
        rs = conn.execute(
            """
            MATCH (x:Complex {name: $name})
            RETURN x.name, x.level
            """,
            {"name": lookup_decl_name},
        )
        while rs.has_next():
            found_any = True
            (cx_name, cx_level) = rs.get_next()
            print(f"=== Complex: {cx_name} (level {cx_level}) ===")
            # Parent.
            rs_p = conn.execute(
                """
                MATCH (p:Complex)-[:CONTAINS]->(x:Complex {name: $name})
                RETURN p.name, p.level
                """,
                {"name": cx_name},
            )
            parents = []
            while rs_p.has_next():
                (pn, pl) = rs_p.get_next()
                parents.append(f"{pn} (level {pl})")
            if parents:
                print(f"  parent          : {', '.join(parents)}")
            # Children.
            rs_c = conn.execute(
                """
                MATCH (x:Complex {name: $name})-[:CONTAINS]->(c:Complex)
                RETURN c.name, c.level ORDER BY c.name
                """,
                {"name": cx_name},
            )
            children = []
            while rs_c.has_next():
                (cn, cl) = rs_c.get_next()
                children.append(f"{cn} (level {cl})")
            if children:
                print(f"  contains        : {', '.join(children)}")
            # Members — commentaries MEMBER_OF this complex.
            rs_m = conn.execute(
                """
                MATCH (c:Commentary)-[:MEMBER_OF]->(x:Complex {name: $name})
                RETURN c.target_kind, c.target_num, c.display_name
                ORDER BY c.target_num
                """,
                {"name": cx_name},
            )
            members = []
            while rs_m.has_next():
                (mk, mn, md) = rs_m.get_next()
                label = f"{mk} {mn}"
                if md:
                    label += f" — {md}"
                members.append(label)
            if members:
                print(f"  members ({len(members)}):")
                for m in members:
                    print(f"    - {m}")
            print()

    # Then try Decl node, if a name lookup was requested.
    if lookup_decl_name:
        rs = conn.execute(
            """
            MATCH (d:Decl {name: $name})
            RETURN d.name, d.kind, d.type_pp, d.namespace, d.file,
                   d.line_start, d.line_end, d.column_start, d.column_end,
                   d.atlas_kind, d.atlas_number, d.atlas_title,
                   d.doc, d.has_sorry, d.is_proposition, d.is_noncomputable,
                   d.arity, d.head_symbol,
                   d.axiom_deps, d.axiom_count, d.extends
            """,
            {"name": lookup_decl_name},
        )
        while rs.has_next():
            found_any = True
            row = rs.get_next()
            (name, k, tp, ns, fl, ls, le, cs, ce,
             ak, an, at,
             doc, sorry_flag, is_prop, nc,
             arity, head, axdeps, axcount, ext) = row
            print(f"=== Decl: {name} ===")
            print(f"  kind           : {k or '(none)'}")
            if ns:
                print(f"  namespace      : {ns}")
            if fl:
                print(f"  file           : {fl}:{ls}:{cs}-{le}:{ce}")
            if ak:
                print(f"  atlas_kind     : {ak}")
                print(f"  atlas_number   : {an or '(none)'}")
                print(f"  atlas_title    : {at or '(none)'}")
            if tp:
                print(f"  type           : {tp}")
            if head:
                print(f"  head_symbol    : {head}")
            if arity:
                print(f"  arity          : {arity}")
            if sorry_flag:
                print(f"  has_sorry      : True")
            if is_prop:
                print(f"  is_proposition : True")
            if nc:
                print(f"  is_noncomputable: True")
            if doc:
                print(f"  doc            : {doc}")
            if ext:
                print(f"  extends        : {ext}")
            if axdeps:
                print(f"  axiom_count    : {axcount}")
                print(f"  axiom_deps     : {axdeps}")
            print()

    if found_any:
        return 0

    # Fuzzy fallback: case-insensitive substring search across Commentary
    # ids and Decl names. If exactly one match, recurse on it. If
    # multiple, list them. If zero, report no match.
    rs = conn.execute("MATCH (c:Commentary) RETURN c.id")
    cmt_ids: list[str] = []
    while rs.has_next():
        # Each row is a 1-tuple `(c.id,)`; [0] and [-1] both pick the
        # only element. NumberReplacer 0 → -1 equivalent here.
        cmt_ids.append(rs.get_next()[0])  # pragma: no mutate
    rs = conn.execute("MATCH (d:Decl) RETURN d.name")
    decl_names: list[str] = []
    while rs.has_next():
        decl_names.append(rs.get_next()[0])  # pragma: no mutate

    needle = (lookup_id if lookup_decl_name is None else lookup_decl_name).lower()
    cmt_hits = [i for i in cmt_ids if needle in i.lower()]
    decl_hits = [n for n in decl_names if needle in n.lower()]

    total = len(cmt_hits) + len(decl_hits)
    # `total` is the sum of two non-negative list lengths, so the only
    # boundaries that matter are 0 / 1 / many. Mutations like `total <=
    # 0` and `total <= 1` are equivalent to `==` in this domain
    # (`<= 0` agrees on the unreachable negative case; `<= 1` is the
    # same as `== 1` when we've already returned for `== 0`). Pragma'd.
    if total == 0:  # pragma: no mutate
        print(f"[atlas show] no Commentary or Decl found for `{ident}`",
              file=sys.stderr)
        return 1
    if total == 1:  # pragma: no mutate
        # Exactly one case-insensitive match — recurse with the canonical
        # spelling so the user sees the full record. In this branch
        # `total == 1` means exactly one of cmt_hits / decl_hits has
        # length 1; the [0] / [-1] mutations on the same 1-element
        # list are equivalent. Pragma'd.
        canonical = cmt_hits[0] if cmt_hits else decl_hits[0]  # pragma: no mutate
        print(
            f"[atlas show] no exact match for `{ident}` — "
            f"falling through to case-insensitive match `{canonical}`:",
            file=sys.stderr,
        )
        args.target = [canonical]
        return cmd_show(args)
    # Multiple matches — list them so the user can pick.
    print(f"[atlas show] no exact match for `{ident}`; did you mean:",
          file=sys.stderr)
    for h in cmt_hits:
        print(f"  Commentary: {h}", file=sys.stderr)
    for h in decl_hits:
        print(f"  Decl:       {h}", file=sys.stderr)
    return 1


def cmd_stats(args: argparse.Namespace) -> int:
    """Feature-coverage report against the dump.

    Cross-checks the dump's marker / kind / atlasNum / commentary-field
    incidence against the Atlas feature registries. Prints a table of
    ✓ / ✗ per feature with first sample. CI-friendly exit code
    (non-zero if anything's missing).
    """
    return stub("stats", args)


def cmd_check(args: argparse.Namespace) -> int:
    """Sanity scan over the dump.

    Reports: orphaned commentary blocks (no target decl), paired-decl
    ambiguities (one commentary, multiple decls), markers without a
    containing decl, `sorry`s outside expected places.
    """
    return stub("check", args)


def cmd_db_init(args: argparse.Namespace) -> int:
    """Create the kuzu DB schema (replaces ad-hoc `schema.cypher` runs)."""
    return stub("db init", args)


def cmd_db_reset(args: argparse.Namespace) -> int:
    """Drop the kuzu DB."""
    return stub("db reset", args)


def cmd_version(args: argparse.Namespace) -> int:
    """Print version info."""
    print("atlas-cli v0.1.0 (skeleton)")
    print(f"atlas_root: {ATLAS_ROOT}")
    return 0


# ---- argparse wiring -------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="atlas",
        description="Atlas CLI — book-style theorem metadata + viewer.",
    )
    sub = p.add_subparsers(dest="verb", required=True, metavar="VERB")

    # dump
    p_dump = sub.add_parser("dump", help="run the dump pipeline")
    p_dump.add_argument("--target", default=DEFAULT_TARGET,
                        help="target Lean module (default: $ATLAS_TARGET_MODULE)")
    p_dump.add_argument("--sha", default=None,
                        help="tag dump with this git SHA (default: git rev-parse HEAD)")
    p_dump.add_argument("--watch", action="store_true",
                        help="re-run on file change (not yet implemented)")
    p_dump.add_argument("--no-tactics", action="store_true",
                        help="skip `lake exe dumptactics` (SubVerso-driven, "
                             "slow / OOM-prone on Mathlib-heavy targets)")
    p_dump.set_defaults(func=cmd_dump)

    # ingest — JSON dumps → atlas.lbug via compass-native.
    p_ing = sub.add_parser("ingest", help="build atlas.lbug from the JSON dumps")
    p_ing.add_argument("--blueprint", default=None,
                       help="blueprint dir (default: <project>/blueprint/)")
    p_ing.set_defaults(func=cmd_ingest)

    # clean — wipe ephemeral artifacts.
    p_clean = sub.add_parser(
        "clean",
        help="wipe ephemeral artifacts (dumps + .lbug + SPA build + wasm pkg)",
    )
    p_clean.set_defaults(func=cmd_clean)

    # build — full pipeline (dump + ingest + compass-wasm + cartograph).
    p_build = sub.add_parser(
        "build",
        help="full rebuild: dump + ingest + compass-wasm + cartograph SPA",
    )
    p_build.add_argument(
        "--target", default=DEFAULT_TARGET,
        help="Lean target (defaults to ATLAS_TARGET_MODULE)",
    )
    p_build.add_argument(
        "--no-tactics", action="store_true",
        help="skip dumptactics during the build's dump phase",
    )
    p_build.set_defaults(func=cmd_build)

    # import
    p_imp = sub.add_parser("import", help="import a dump into the kuzu DB")
    p_imp.add_argument("path", nargs="?", default=None,
                       help="dump file or directory (default: <project>/blueprint/)")
    p_imp.set_defaults(func=cmd_import)

    # serve. Port 8765 is the canonical "atlas serve" port — document it
    # everywhere so `nixos-firewall-tool open tcp 8765` works out of the
    # box. Host defaults to 0.0.0.0 so the firewall opening actually
    # buys you something; pass `--host 127.0.0.1` for loopback-only.
    p_srv = sub.add_parser("serve", help="serve cartograph (auto dump+ingest if needed)")
    p_srv.add_argument("--port", type=int, default=8765,
                       help="HTTP port (default 8765 — the canonical atlas port)")
    p_srv.add_argument("--host", default="0.0.0.0",
                       help="bind address (default 0.0.0.0 — all interfaces)")
    p_srv.add_argument("--refresh", action="store_true",
                       help="force re-dump + re-ingest before serving")
    p_srv.add_argument("--no-dump", action="store_true",
                       help="skip the dump step on auto-refresh (ingest only — useful "
                            "when the JSON dumps are fresh but compass changed)")
    p_srv.add_argument("--target", default=DEFAULT_TARGET,
                       help="Lean target for the auto-dump (defaults to ATLAS_TARGET_MODULE)")
    p_srv.add_argument("--no-tactics", action="store_true",
                       help="skip dumptactics during the auto-dump")
    p_srv.add_argument("--watch", action="store_true",
                       help="auto re-dump + re-import on change (not yet implemented)")
    p_srv.set_defaults(func=cmd_serve)

    # query / q
    p_qry = sub.add_parser("query", help="run an ad-hoc Cypher query")
    p_qry.add_argument("cypher", help="Cypher query string, or @<file>")
    p_qry.set_defaults(func=cmd_query)

    p_q = sub.add_parser("q", help="run a bundled Cypher query by name")
    p_q.add_argument("name", nargs="?", default=None,
                     help="bundled query name (omit to list)")
    p_q.add_argument("--list", action="store_true", help="list bundled queries")
    p_q.set_defaults(func=cmd_q)

    # refs — first-order references for a Lean ident
    p_refs = sub.add_parser(
        "refs",
        help="show first-order references for a Lean ident",
        description=(
            "Print outgoing and/or incoming references for a Lean ident. "
            "Surfaces both REFERENCES (Commentary→Commentary, from v2 "
            "external tagging) and USES (Decl→Decl, from atlas-tagged "
            "decls)."
        ),
    )
    p_refs.add_argument("ident", help="Lean identifier (e.g. `Equiv.Perm`)")
    p_refs.add_argument(
        "--direction",
        choices=["outgoing", "incoming", "both"],
        default="outgoing",
        help="reference direction (default: outgoing)",
    )
    # Shorthand aliases.
    p_refs.add_argument("--incoming", dest="direction",
                        action="store_const", const="incoming",
                        help="alias for --direction incoming")
    p_refs.add_argument("--both", dest="direction",
                        action="store_const", const="both",
                        help="alias for --direction both")
    p_refs.set_defaults(func=cmd_refs)

    # show
    p_show = sub.add_parser(
        "show",
        help="print one node's metadata from the kuzu DB",
        description=(
            "Look up by Lean ident (single arg, e.g. `Equiv.Perm`) "
            "OR by atlas-tagged kind+num (two args, e.g. `lemma 1.0.31`)."
        ),
    )
    p_show.add_argument(
        "target",
        nargs="+",
        help="<Lean.Ident>  OR  <kind> <num>",
    )
    p_show.set_defaults(func=cmd_show)

    # stats
    p_stats = sub.add_parser("stats", help="feature-coverage report")
    p_stats.add_argument("--json", action="store_true",
                         help="emit JSON instead of a table")
    p_stats.set_defaults(func=cmd_stats)

    # check
    p_check = sub.add_parser("check", help="sanity scan over the dump")
    p_check.set_defaults(func=cmd_check)

    # db init / db reset
    p_db = sub.add_parser("db", help="kuzu DB operations")
    db_sub = p_db.add_subparsers(dest="db_verb", required=True, metavar="DB_VERB")
    p_db_init = db_sub.add_parser("init", help="create the kuzu DB schema")
    p_db_init.set_defaults(func=cmd_db_init)
    p_db_reset = db_sub.add_parser("reset", help="drop the kuzu DB")
    p_db_reset.set_defaults(func=cmd_db_reset)

    # version
    p_ver = sub.add_parser("version", help="print version info")
    p_ver.set_defaults(func=cmd_version)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no mutate
    sys.exit(main())
