#!/usr/bin/env python3
"""
Ingest the theorem-graph JSON dumps into a Kuzu database.

Reads:
  blueprint/decls.json      — produced by `lake exe dumpdecls`
  blueprint/modules.json    — produced by `lake exe dumpimports`
  blueprint/tactics.json    — produced by `lake exe dumptactics` (optional)
  blueprint/commentary.json — produced by `lake exe dumpdecls` (v2 #135)

Writes:
  blueprint/graph.kuzu/    — Kuzu database directory

Re-runnable: drops & recreates the database each time. The schema lives in
scripts/schema.cypher so it can be tweaked without touching this script.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import kuzu


import os

# Consumer-project root: cwd at invocation, override via env. This lets
# the atlas CLI invoke ingest.py from any consumer project (high-tide,
# giyf, etc.) and have it write to the consumer's blueprint dir.
PROJECT_ROOT = Path(os.environ.get("ATLAS_PROJECT_ROOT", os.getcwd())).resolve()
# Blueprint dir: env var > consumer-project default. Same precedence as
# scripts/atlas.py's BLUEPRINT_DIR so the CLI and ingest stay aligned
# under test isolation (ATLAS_BLUEPRINT_DIR points both at a tmpdir).
BLUEPRINT_DIR = Path(os.environ.get(
    "ATLAS_BLUEPRINT_DIR", str(PROJECT_ROOT / "blueprint"))).resolve()
DB_PATH = BLUEPRINT_DIR / "graph.kuzu"
# Schema lives in the atlas repo, resolved from this script's location.
ATLAS_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ATLAS_ROOT / "scripts" / "schema.cypher"


def load_json(path: Path):
    if not path.exists():
        return None
    return json.loads(path.read_text())


def run_schema(conn: kuzu.Connection) -> None:
    """Execute each statement in schema.cypher. Statements separated by ';' on
    their own line; lines starting with '//' are treated as comments."""
    raw = SCHEMA_PATH.read_text()
    # Strip line comments before splitting on ';'.
    cleaned_lines = []
    for line in raw.splitlines():
        stripped = line.strip()
        if stripped.startswith("//"):
            continue
        cleaned_lines.append(line)
    body = "\n".join(cleaned_lines)
    for stmt in body.split(";"):
        stmt = stmt.strip()
        if stmt:
            conn.execute(stmt)


def insert_decls(conn: kuzu.Connection, decls: list[dict]) -> int:
    for d in decls:
        # Coerce nullable line numbers.
        line_start = d.get("line_start")
        line_end = d.get("line_end")
        col_start = d.get("column_start")
        col_end = d.get("column_end")
        # Mining surface #6: axiom deps as a comma-joined string.
        axiom_deps_list = d.get("axiom_deps") or []
        axiom_deps_str = (
            ",".join(axiom_deps_list)
            if isinstance(axiom_deps_list, list) else ""
        )
        axiom_count = len(axiom_deps_list) if isinstance(axiom_deps_list, list) else 0
        # Mining surface #9: extends parents as a comma-joined string.
        extends_list = d.get("extends") or []
        extends_str = (
            ",".join(extends_list)
            if isinstance(extends_list, list) else ""
        )
        conn.execute(
            """
            CREATE (:Decl {
              name: $name, kind: $kind, type_raw: $type_raw, type_pp: $type_pp,
              doc: $doc, namespace: $namespace, file: $file,
              line_start: $line_start, line_end: $line_end,
              column_start: $column_start, column_end: $column_end,
              has_sorry: $has_sorry, is_proposition: $is_proposition,
              is_noncomputable: $is_noncomputable,
              arity: $arity, head_symbol: $head_symbol,
              axiom_deps: $axiom_deps, axiom_count: $axiom_count,
              extends: $extends,
              atlas_kind: $atlas_kind, atlas_number: $atlas_number,
              atlas_title: $atlas_title
            })
            """,
            {
                "name": d["name"],
                "kind": d["kind"],
                "type_raw": d.get("type", ""),
                "type_pp": d.get("type_pp", ""),
                "doc": d.get("doc", ""),
                "namespace": d.get("namespace", ""),
                "file": d.get("file", ""),
                "line_start": line_start if line_start is not None else -1,
                "line_end": line_end if line_end is not None else -1,
                "column_start": col_start if col_start is not None else -1,
                "column_end": col_end if col_end is not None else -1,
                "has_sorry": d.get("has_sorry", False),
                "is_proposition": d.get("is_proposition", False),
                "is_noncomputable": d.get("is_noncomputable", False),
                "arity": d.get("arity", 0),
                "head_symbol": d.get("head_symbol", ""),
                "axiom_deps": axiom_deps_str,
                "axiom_count": axiom_count,
                "extends": extends_str,
                # Atlas attribute metadata. JSON `null` from the dumper
                # (decl had no `@[atlas …]`) maps cleanly to Kuzu NULL.
                "atlas_kind": d.get("atlas_kind"),
                "atlas_number": d.get("atlas_number"),
                "atlas_title": d.get("atlas_title"),
            },
        )
    return len(decls)


def insert_modules(conn: kuzu.Connection, mods: list[dict]) -> int:
    for m in mods:
        conn.execute(
            "CREATE (:Module {name: $name, file: $file})",
            {"name": m["name"], "file": m.get("file", "")},
        )
    return len(mods)


def insert_uses_edges(conn: kuzu.Connection, decls: list[dict]) -> int:
    """USES edges: skip dst names not present as a Decl node (these are
    `_proof_N` / `_simp_N` auxiliaries pruned by the dumper's denylist)."""
    decl_names = {d["name"] for d in decls}
    n = 0
    for d in decls:
        src = d["name"]
        for dst in d.get("deps", []):
            if dst not in decl_names or dst == src:
                continue
            conn.execute(
                """
                MATCH (a:Decl {name: $src}), (b:Decl {name: $dst})
                CREATE (a)-[:USES]->(b)
                """,
                {"src": src, "dst": dst},
            )
            n += 1
    return n


def insert_declared_in(
    conn: kuzu.Connection, decls: list[dict], mods: list[dict]
) -> int:
    mod_names = {m["name"] for m in mods}
    n = 0
    for d in decls:
        mod = d.get("module", "")
        if mod and mod in mod_names:
            conn.execute(
                """
                MATCH (a:Decl {name: $decl}), (m:Module {name: $mod})
                CREATE (a)-[:DECLARED_IN]->(m)
                """,
                {"decl": d["name"], "mod": mod},
            )
            n += 1
    return n


def insert_imports_edges(conn: kuzu.Connection, mods: list[dict]) -> int:
    mod_names = {m["name"] for m in mods}
    n = 0
    for m in mods:
        src = m["name"]
        for dst in m.get("imports", []):
            if dst in mod_names:
                conn.execute(
                    """
                    MATCH (a:Module {name: $src}), (b:Module {name: $dst})
                    CREATE (a)-[:IMPORTS]->(b)
                    """,
                    {"src": src, "dst": dst},
                )
                n += 1
    return n


def insert_commentary(
    conn: kuzu.Connection, blocks: list[dict], decls: list[dict]
) -> tuple[int, int]:
    """Insert Commentary nodes and COMMENTS_ON edges to existing Decl nodes.

    v2 #135. Each block from blueprint/commentary.json becomes one Commentary
    node, keyed by `external_target` when set (external form) or the
    fallback `kind/num` key. The COMMENTS_ON edge is created only when the
    target Decl exists in our local environment — external mathlib decls
    typically won't, but the Commentary node itself carries the
    `external_target` string so downstream queries can still find it.
    """
    decl_names = {d["name"] for d in decls}
    n_nodes = 0
    n_edges = 0
    seen_ids: set[str] = set()
    for b in blocks:
        ext = b.get("external_target")
        if ext:
            cid = ext
        else:
            cid = f"{b.get('target_kind', '')}/{b.get('target_num', '')}"
        if cid in seen_ids:
            # Multiple commentary blocks for the same target — disambiguate
            # by appending a counter so the PRIMARY KEY constraint holds.
            i = 2
            while f"{cid}#{i}" in seen_ids:
                i += 1
            cid = f"{cid}#{i}"
        seen_ids.add(cid)
        # `decl` may be a string (single match), a JSON-array of strings
        # (paired-decl case), or None. For the kuzu node, stringify if
        # array.
        decl_field = b.get("decl")
        if isinstance(decl_field, list):
            decl_str = ",".join(decl_field)
        elif decl_field is None:
            decl_str = ""
        else:
            decl_str = decl_field
        tags = b.get("tags") or []
        tags_str = ",".join(tags) if isinstance(tags, list) else (tags or "")
        aliases = b.get("aliases") or []
        aliases_str = ",".join(aliases) if isinstance(aliases, list) else ""
        alias_refs = b.get("alias_refs") or []
        alias_refs_str = ",".join(
            f"{a.get('kind', '')}/{a.get('num', '')}" for a in alias_refs
        ) if isinstance(alias_refs, list) else ""
        suppressed = bool(b.get("suppressed", False))
        conn.execute(
            """
            CREATE (:Commentary {
              id: $id,
              target_kind: $target_kind,
              target_num: $target_num,
              external_target: $external_target,
              decl: $decl,
              page: $page,
              page_end: $page_end,
              display_name: $display_name,
              preface: $preface,
              notes: $notes,
              tags: $tags,
              aliases: $aliases,
              alias_refs: $alias_refs,
              suppressed: $suppressed
            })
            """,
            {
                "id": cid,
                "target_kind": b.get("target_kind", ""),
                "target_num": b.get("target_num", ""),
                "external_target": ext or "",
                "decl": decl_str,
                "page": b.get("page") or "",
                "page_end": b.get("page_end") or "",
                "display_name": b.get("name") or "",
                "preface": b.get("preface") or "",
                "notes": b.get("notes") or "",
                "tags": tags_str,
                "aliases": aliases_str,
                "alias_refs": alias_refs_str,
                "suppressed": suppressed,
            },
        )
        n_nodes += 1
        # Link to existing Decl. For external commentary, the target may
        # not be in our decls.json (mathlib decls aren't dumped); skip
        # gracefully when the Decl isn't there.
        target_name = ext or (decl_str if decl_str and "," not in decl_str else None)
        if target_name and target_name in decl_names:
            conn.execute(
                """
                MATCH (c:Commentary {id: $cid}), (d:Decl {name: $dn})
                CREATE (c)-[:COMMENTS_ON]->(d)
                """,
                {"cid": cid, "dn": target_name},
            )
            n_edges += 1

    # Second pass: REFERENCES edges between Commentary nodes. The Lean
    # dumper has already computed each block's `uses` array (other
    # tagged decls referenced at the kernel level); we just translate
    # each into an edge.
    n_ref_edges = 0
    for b in blocks:
        ext = b.get("external_target")
        if not ext:
            continue
        src_id = ext if ext in seen_ids else None
        # The id may have been disambiguated (#2 etc.) if duplicate.
        # For the REFERENCES pass we look up by external_target instead.
        for use in b.get("uses", []) or []:
            conn.execute(
                """
                MATCH (src:Commentary), (dst:Commentary)
                WHERE src.external_target = $src AND dst.external_target = $dst
                CREATE (src)-[:REFERENCES]->(dst)
                """,
                {"src": ext, "dst": use},
            )
            n_ref_edges += 1

    # Third pass: ALTERNATE_OF edges (#139 Phase 4). Each block with an
    # `alternate_of` field points back at the canonical result. Match
    # by (target_kind, target_num) on both sides.
    n_alt_edges = 0
    for b in blocks:
        alt_of = b.get("alternate_of")
        if not alt_of:
            continue
        conn.execute(
            """
            MATCH (src:Commentary {target_kind: $sk, target_num: $sn}),
                  (dst:Commentary {target_kind: $dk, target_num: $dn})
            CREATE (src)-[:ALTERNATE_OF]->(dst)
            """,
            {
                "sk": b["target_kind"], "sn": b["target_num"],
                "dk": alt_of["kind"],   "dn": alt_of["num"],
            },
        )
        n_alt_edges += 1

    # Fourth pass: natural complexes (#141 Phase 5). Each decl's
    # `complex_path` is the list of prefix-num strings — e.g.
    # `1.2.B.a` → ["1", "1.2", "1.2.B"]. Create dedup'd Complex
    # nodes, MEMBER_OF edges from each Commentary to each prefix,
    # and CONTAINS edges between adjacent complex levels.
    seen_complexes: set[str] = set()
    contains_pairs: set[tuple[str, str]] = set()
    n_complex_nodes = 0
    n_member_edges = 0
    n_contains_edges = 0
    for b in blocks:
        path = b.get("complex_path") or []
        for level, name in enumerate(path, start=1):
            if name not in seen_complexes:
                conn.execute(
                    "CREATE (:Complex {name: $n, level: $l})",
                    {"n": name, "l": level},
                )
                seen_complexes.add(name)
                n_complex_nodes += 1
            # MEMBER_OF: this commentary → this complex
            conn.execute(
                """
                MATCH (c:Commentary {target_kind: $sk, target_num: $sn}),
                      (x:Complex {name: $cn})
                CREATE (c)-[:MEMBER_OF]->(x)
                """,
                {
                    "sk": b["target_kind"], "sn": b["target_num"],
                    "cn": name,
                },
            )
            n_member_edges += 1
        # CONTAINS edges between adjacent prefix complexes — parent → child.
        # Each consecutive pair in path gets an edge if we haven't already.
        for parent, child in zip(path, path[1:]):
            if (parent, child) in contains_pairs:
                continue
            conn.execute(
                """
                MATCH (p:Complex {name: $pn}), (c:Complex {name: $cn})
                CREATE (p)-[:CONTAINS]->(c)
                """,
                {"pn": parent, "cn": child},
            )
            contains_pairs.add((parent, child))
            n_contains_edges += 1
    return (
        n_nodes + n_complex_nodes,
        n_edges + n_ref_edges + n_alt_edges + n_member_edges + n_contains_edges,
    )


def insert_tactics(conn: kuzu.Connection, tac_entries: list[dict]) -> tuple[int, int, int]:
    """Insert Tactic nodes (deduplicated) and USED_TACTIC edges. Returns
    (n_tactic_nodes, n_edges, n_decls_with_tactics).

    Input shape: a flat list of `{decl, tactic, line}` rows, one per
    tactic occurrence. We regroup by decl here so the USED_TACTIC edge
    can carry a per-(decl, tactic) aggregate count + earliest line.
    The flat form is what `lake exe dumptactics` writes; older callers
    that produce the grouped `{decl, tactics: [...]}` shape continue
    to work as a fallback below.
    """
    # Normalize to per-decl grouping.
    grouped: dict[str, list[dict]] = {}
    for row in tac_entries:
        if "tactic" in row:
            # Flat form from `lake exe dumptactics`.
            d = row["decl"]
            grouped.setdefault(d, []).append({
                "name": row["tactic"],
                "line": row.get("line", -1),
                "goals": row.get("goals", -1),
            })
        elif "tactics" in row:
            # Grouped form (legacy / future callers).
            d = row["decl"]
            grouped.setdefault(d, []).extend(row["tactics"])
    seen: set[str] = set()
    n_edges = 0
    for d, ts in grouped.items():
        for t in ts:
            seen.add(t["name"])
    for tac in seen:
        conn.execute("CREATE (:Tactic {name: $n})", {"n": tac})
    # Emit one TacticOccurrence node per tactic line so #8 queries
    # can pivot on (decl, line, goals_before) without aggregating
    # back from the per-pair USED_TACTIC edge.
    occ_counter = 0
    for decl, ts in grouped.items():
        for t in ts:
            occ_counter += 1
            occ_id = f"{decl}#{occ_counter}"
            conn.execute(
                """
                CREATE (:TacticOccurrence {
                  id: $id, decl: $decl, tactic: $tname,
                  line: $line, goals_before: $goals
                })
                """,
                {
                    "id": occ_id, "decl": decl, "tname": t["name"],
                    "line": t.get("line", -1),
                    "goals": t.get("goals", -1),
                },
            )
            conn.execute(
                """
                MATCH (o:TacticOccurrence {id: $oid}), (d:Decl {name: $decl})
                CREATE (o)-[:OCCURS_IN]->(d)
                """,
                {"oid": occ_id, "decl": decl},
            )
            conn.execute(
                """
                MATCH (o:TacticOccurrence {id: $oid}), (t:Tactic {name: $tname})
                CREATE (o)-[:OF_KIND]->(t)
                """,
                {"oid": occ_id, "tname": t["name"]},
            )
    # USED_TACTIC keeps the aggregated per-(decl, tactic) count for the
    # cheap "tactic hotspots" query path; the per-occurrence shape
    # above is for goal-state queries.
    for decl, ts in grouped.items():
        # Aggregate by tactic name; keep earliest line.
        agg: dict[str, dict] = {}
        for t in ts:
            name = t["name"]
            line = t.get("line", -1)
            if name not in agg:
                agg[name] = {"count": 0, "line": line}
            agg[name]["count"] += 1
            if line < agg[name]["line"] or agg[name]["line"] == -1:
                agg[name]["line"] = line
        for tname, info in agg.items():
            conn.execute(
                """
                MATCH (d:Decl {name: $decl}), (t:Tactic {name: $tname})
                CREATE (d)-[:USED_TACTIC {line: $line, count: $count}]->(t)
                """,
                {
                    "decl": decl,
                    "tname": tname,
                    "line": info["line"],
                    "count": info["count"],
                },
            )
            n_edges += 1
    return (len(seen), n_edges, len(grouped))


def main() -> None:
    decls = load_json(BLUEPRINT_DIR / "decls.json")
    if decls is None:
        raise SystemExit("blueprint/decls.json not found — run `lake exe dumpdecls` first.")

    modules = load_json(BLUEPRINT_DIR / "modules.json") or []
    tactics = load_json(BLUEPRINT_DIR / "tactics.json") or []
    commentary = load_json(BLUEPRINT_DIR / "commentary.json") or []

    # Idempotent: nuke any existing DB before creating fresh. Kuzu uses a
    # single-file format these days; older versions used a directory.
    if DB_PATH.exists():
        if DB_PATH.is_dir():
            shutil.rmtree(DB_PATH)
        else:
            DB_PATH.unlink()
    for sidecar in BLUEPRINT_DIR.glob("graph.kuzu.*"):
        sidecar.unlink()

    db = kuzu.Database(str(DB_PATH))
    conn = kuzu.Connection(db)

    run_schema(conn)
    n_decls = insert_decls(conn, decls)
    n_mods = insert_modules(conn, modules)
    n_uses = insert_uses_edges(conn, decls)
    n_declared = insert_declared_in(conn, decls, modules)
    n_imports = insert_imports_edges(conn, modules)
    n_tac_nodes, n_tac_edges, n_decls_with_tac = insert_tactics(conn, tactics)
    n_cmt_nodes, n_cmt_edges = insert_commentary(conn, commentary, decls)

    print(
        f"Ingested: {n_decls} decls, {n_mods} modules, "
        f"{n_uses} USES edges, {n_declared} DECLARED_IN edges, "
        f"{n_imports} IMPORTS edges, "
        f"{n_tac_nodes} tactics in {n_decls_with_tac} decls "
        f"({n_tac_edges} USED_TACTIC edges), "
        f"{n_cmt_nodes} commentary nodes ({n_cmt_edges} COMMENTS_ON edges)."
    )


if __name__ == "__main__":
    main()
