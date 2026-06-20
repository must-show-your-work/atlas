# Default: build Atlas + AtlasTest.
default: build

# Build the Atlas library and its smoke test.
build:
    lake build Atlas AtlasTest

# Run the smoke test. AtlasTest.lean is structured around `#check` /
# `#eval` directives that print on a clean build — the build itself
# is the test. Rebuilding from scratch (after `just clean`) is the
# most thorough check.
test:
    lake build AtlasTest

# Wipe Lake's build cache. Use before `just build` if you need a true
# from-scratch elaboration (e.g. to verify the macros + env extension
# still wire up without relying on stale `.olean`s).
clean:
    lake clean

# Refresh `lake-manifest.json` to whatever Mathlib HEAD currently is.
# Mathlib is pinned by manifest, so this is a deliberate bump.
update:
    lake update

# ---------------------------------------------------------------------
# Graph / display pipeline (checkpointed from GIYF).
#
# These recipes will not work as-is in a standalone Atlas package —
# the Lean dumpers in `scripts/` hardcode `import Geometry` and the
# Python pipeline expects `blueprint/`-relative paths. See
# CHECKPOINT.md for what needs adapting when Atlas truly migrates.
# ---------------------------------------------------------------------

# Rebuild the theorem graph database from a clean Lean build.
# Requires `nix develop` so `kuzu` (CLI + Python) and venv are on PATH.
graph:
    lake build
    lake exe dumpdecls
    lake exe dumpimports
    -python scripts/run_dumptactics.py
    python scripts/ingest.py
    python scripts/export_graph.py

# Serve the static dep-graph viewer over HTTP (browsers block `file://`
# `fetch` of sibling JSON, so a local server is the path of least
# resistance). Assumes `just graph` has produced blueprint/graph.json.
graph-view port="8765":
    @echo "Open http://localhost:{{port}}/scripts/graph.html"
    @python -m http.server {{port}}

# Serve the table-of-contents viewer (parallel to `graph-view`). Same
# data source; left pane lists all atlas decls grouped by kind/file,
# right pane renders the selected decl's card. The card layout here is
# the source of truth that the graph view will eventually adopt.
toc-view port="8765":
    @echo "Open http://localhost:{{port}}/scripts/toc.html"
    @python -m http.server {{port}}

# Run a bundled query, or list them when called with no name.
#   `just q`              — list all queries with one-line descriptions
#   `just q sorry_blocked`— print the query's legend, then run it
q name="":
    @./scripts/q.sh "{{name}}"

# ---------------------------------------------------------------------
# CLI tests (Python).
# ---------------------------------------------------------------------

# Run the pytest suite against the atlas CLI (uses a session-scoped
# Mereology fixture; ~10s for a clean run).
pytest:
    .venv/bin/python -m pytest tests/ -v

# Cosmic-ray mutation testing. SLOW — runs the full pytest suite once
# per mutation. Use as a periodic / pre-release sweep, not per-commit.
#
# Runs inside a sibling git worktree at `../atlas-mutate` so the main
# checkout is never live-edited (cosmic-ray rewrites the target file
# between mutants; mid-sweep it conflicts with any normal work in the
# main tree). The worktree is created on first `mutate-init` and kept
# until `mutate-clean` removes it.
#
#   just mutate-init    — provision worktree + enumerate mutations
#   just mutate         — execute (interruptible; resumable via the
#                          session DB inside the worktree)
#   just mutate-report  — per-mutant verdict
#   just mutate-rate    — overall kill rate
#   just mutate-clean   — tear down the worktree (sweep is then gone)
mutate-worktree := "../atlas-mutate"

mutate-setup:
    #!/usr/bin/env bash
    set -euo pipefail
    if [ -d "{{mutate-worktree}}" ]; then
        echo "[mutate] worktree exists at {{mutate-worktree}}; reusing"
    else
        echo "[mutate] creating worktree at {{mutate-worktree}}"
        git worktree add "{{mutate-worktree}}" HEAD
        # Provision the venv inside the worktree so the test command
        # has its own kuzu/pytest install. `bin/atlas` auto-bootstraps
        # on first invocation.
        (cd "{{mutate-worktree}}" && ./bin/atlas version >/dev/null 2>&1) || true
    fi

mutate-init: mutate-setup
    #!/usr/bin/env bash
    set -euo pipefail
    # Pre-build the fixture blueprint once. The Lean output is constant
    # across mutations of scripts/atlas.py, so every mutant run can
    # reuse this. ~45s up-front, saves ~45s × n_mutants downstream.
    cd "{{mutate-worktree}}"
    if [ ! -d ".mutate-fixture/graph.kuzu" ]; then
        echo "[mutate-init] pre-building fixture blueprint at .mutate-fixture/"
        ATLAS_BLUEPRINT_DIR="$PWD/.mutate-fixture" \
          bin/atlas dump --target=Mereology
    else
        echo "[mutate-init] reusing existing .mutate-fixture/ blueprint"
    fi
    .venv/bin/cosmic-ray init cosmic-ray.toml cr-session.sqlite
    # Drop mutations on lines marked `# pragma: no mutate` — equivalent
    # or unreachable code we've documented as un-killable. Removes them
    # from the session DB so they don't show up in the rate or report.
    .venv/bin/cr-filter-pragma cr-session.sqlite

mutate: mutate-setup
    cd "{{mutate-worktree}}" && .venv/bin/cosmic-ray exec cosmic-ray.toml cr-session.sqlite

mutate-report:
    cd "{{mutate-worktree}}" && .venv/bin/cosmic-ray dump cr-session.sqlite | .venv/bin/cr-report

mutate-rate:
    cd "{{mutate-worktree}}" && .venv/bin/cosmic-ray dump cr-session.sqlite | .venv/bin/cr-rate

mutate-clean:
    git worktree remove --force "{{mutate-worktree}}"
