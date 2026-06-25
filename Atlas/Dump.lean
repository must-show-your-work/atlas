/-
Atlas/Dump.lean — v2 commentary dump library.

Provides `Atlas.Dump.dumpCommentary` and helpers so consumer projects
can wire up a tiny `lean_exe dumpv2` that imports their library and
calls this function. Atlas owns the JSON shape; consumers own which
module the env is loaded from.

Consumer wiring pattern (e.g. high-tide/scripts/DumpV2.lean):

  import Atlas
  import Atlas.Dump
  import MyProject

  def main : IO Unit := Atlas.Dump.dumpCommentary `MyProject

The dumper walks the imported env, collects every CommentaryBlock
(both local and from imported modules), serializes to JSON, and writes
`blueprint/commentary.json`. The atlas CLI (`scripts/atlas.py dump`)
orchestrates lake build + this exe + ingest.py.
-/

import Lean
import Atlas.Basic
import Atlas.Commentary
import Atlas.Frontmatter

open Lean

namespace Atlas.Dump

/-- Minimal JSON-escape: backslash, quote, newline, tab, return. -/
def jsonEscape (s : String) : String :=
  s.foldl (init := "") fun acc c =>
    match c with
    | '\\' => acc ++ "\\\\"
    | '"'  => acc ++ "\\\""
    | '\n' => acc ++ "\\n"
    | '\t' => acc ++ "\\t"
    | '\r' => acc ++ "\\r"
    | c    => acc.push c

def optStr : Option String → String
  | some s => s!"\"{jsonEscape s}\""
  | none   => "null"

/-- Walk imported entries of an env extension. `addImportedFn` doesn't
    always merge reliably across module boundaries; we read each
    module's entries explicitly. -/
def markersFromImports {α} [Inhabited α] (ext : SimplePersistentEnvExtension α (Array α))
    (env : Environment) : Array α := Id.run do
  let mut out : Array α := #[]
  let n := env.allImportedModuleNames.size
  let mut i : Nat := 0
  while i < n do
    let entries := PersistentEnvExtension.getModuleEntries ext env i
    for row in entries do
      out := out.push row
    i := i + 1
  return out

/-- Walk `e`'s subtree and return the set of `Const` names it references.
    Used to compute the "uses" set per Commentary block — see
    `collectReferencedTaggedNames`. -/
def collectConstsInExpr (e : Expr) : NameSet :=
  e.foldConsts {} fun n acc => acc.insert n

/-- For the decl named `target`, walk its kernel-level type and value
    (if any), collect referenced constants, and intersect with `tagged`.
    The result is the subset of `tagged` that this decl actually
    references at the kernel level.

    Used to surface cross-references in the atlas graph between
    externally-tagged decls. If tagged decls T and U both have
    `atlas commentary for ...` blocks and T's body uses U, then the
    edge T → U materializes in the kuzu DB. -/
def collectReferencedTaggedNames
    (env : Environment) (target : Name) (tagged : NameSet) : Array Name := Id.run do
  match env.find? target with
  | none => pure #[]
  | some ci =>
    let mut found : NameSet := collectConstsInExpr ci.type
    match ci.value? with
    | some v => found := found.union (collectConstsInExpr v)
    | none => pure ()
    let mut filtered : Array Name := #[]
    for n in found.toList do
      if tagged.contains n && n != target then
        filtered := filtered.push n
    return filtered

/-- JSON for one CommentaryBlock. Emits the v2 schema including
    `external_target` and `uses` (cross-references to other tagged
    decls). External-target blocks short-circuit the declByKindNum
    lookup; the target is the resolved name itself. -/
def cbJson (uses : Array Name) (extraAliases : Array Name)
    (cb : Atlas.CommentaryBlock) : String :=
  let declStr := match cb.externalTarget? with
    | some n => s!"\"{jsonEscape n.toString}\""
    | none   => "null"
  let extStr := match cb.externalTarget? with
    | some n => s!"\"{jsonEscape n.toString}\""
    | none   => "null"
  -- Merge decl-time `aliasList` (from the `aliases [...]` clause) with
  -- retroactive aliases (from `atlas alias <kind> <num> => <ident>`).
  -- Both flow into the same JSON field — consumers see one unified
  -- list of alternate names per decl.
  let mergedAliases := cb.aliasList ++ extraAliases
  let aliasesJson :=
    "[" ++ (mergedAliases.toList.map (fun n => s!"\"{jsonEscape n.toString}\"")
            |> String.intercalate ",") ++ "]"
  let aliasRefsJson :=
    let entries := cb.aliasRefs.toList.map fun (k, n) =>
      "{\"kind\":\"" ++ jsonEscape k ++ "\",\"num\":\"" ++ jsonEscape n ++ "\"}"
    "[" ++ String.intercalate "," entries ++ "]"
  let alternateOfJson :=
    match cb.alternateOf? with
    | none        => "null"
    | some (k, n) =>
      "{\"kind\":\"" ++ jsonEscape k ++ "\",\"num\":\"" ++ jsonEscape n ++ "\"}"
  -- #141 Phase 5: natural complex membership. Each decl's atlas num
  -- implicitly groups it under every prefix of that num. `1.2.B.a` is
  -- a member of complexes `1.2.B`, `1.2`, and `1`. Computed here from
  -- the targetNum by splitting on `.` and emitting all proper prefixes
  -- (excluding the leaf itself — that's the decl, not a complex).
  -- External-target nodes get an empty path; the frontend's coarse
  -- view treats them as orphans of their complex's home file.
  let complexPathJson :=
    match cb.externalTarget? with
    | some _ => "[]"
    | none =>
      let segs := cb.targetNum.splitOn "."
      let n := segs.length
      -- prefixes of length 1..n-1 (skip the leaf == full num)
      let prefixes : List String := (List.range (n - 1)).map fun i =>
        (segs.take (i + 1) |> String.intercalate ".")
      "[" ++ String.intercalate "," (prefixes.map fun p => s!"\"{jsonEscape p}\"") ++ "]"
  let resStartJson :=
    match cb.resultLineStart? with
    | some n => toString n
    | none   => "null"
  let resEndJson :=
    match cb.resultLineEnd? with
    | some n => toString n
    | none   => "null"
  let alsoNumbersJson :=
    let entries := cb.alsoNumbers.toList.map fun (e, n) =>
      "{\"edition\":\"" ++ jsonEscape e ++ "\",\"number\":\"" ++ jsonEscape n ++ "\"}"
    "[" ++ String.intercalate "," entries ++ "]"
  let absentInJson :=
    "[" ++ (cb.absentIn.toList.map (fun e => s!"\"{jsonEscape e}\"")
            |> String.intercalate ",") ++ "]"
  let tagsJson :=
    "[" ++ (cb.tagList.toList.map (fun t => s!"\"{jsonEscape t}\"")
            |> String.intercalate ",") ++ "]"
  let usesJson :=
    "[" ++ (uses.toList.map (fun n => s!"\"{jsonEscape n.toString}\"")
            |> String.intercalate ",") ++ "]"
  let fields : Array String := #[
    s!"\"target_kind\":\"{jsonEscape cb.targetKind}\"",
    s!"\"target_num\":\"{jsonEscape cb.targetNum}\"",
    s!"\"external_target\":{extStr}",
    s!"\"decl\":{declStr}",
    s!"\"page\":{optStr cb.bookPage?}",
    s!"\"page_end\":{optStr cb.bookEnd?}",
    s!"\"name\":{optStr cb.displayName?}",
    s!"\"aliases\":{aliasesJson}",
    s!"\"alias_refs\":{aliasRefsJson}",
    s!"\"alternate_of\":{alternateOfJson}",
    s!"\"result_line_start\":{resStartJson}",
    s!"\"result_line_end\":{resEndJson}",
    s!"\"also_numbers\":{alsoNumbersJson}",
    s!"\"absent_in\":{absentInJson}",
    s!"\"complex_path\":{complexPathJson}",
    s!"\"preface\":{optStr cb.bookPreface?}",
    s!"\"notes\":{optStr cb.authorNotes?}",
    s!"\"tags\":{tagsJson}",
    s!"\"suppressed\":{if cb.suppressed then "true" else "false"}",
    s!"\"uses\":{usesJson}"
  ]
  "{" ++ String.intercalate "," fields.toList ++ "}"

/-- Dump all v2 commentary blocks from the given target module's env
    to `blueprint/commentary.json` (relative to cwd). The target
    module determines what's imported; pass the consumer's library
    root (e.g. `HighTide`, `Geometry`, etc.).

    For external-target commentary blocks, also walks the target's
    kernel value/type and emits a `uses` field listing every other
    tagged decl referenced. This is what materializes the
    cross-reference graph: tag T and U, where T uses U → an edge
    appears.

    Consumer wiring:
    ```
    import Atlas
    import Atlas.Dump
    import HighTide

    def main : IO Unit := Atlas.Dump.dumpCommentary `HighTide
    ```
-/
def dumpCommentary (target : Name) : IO Unit := do
  initSearchPath (← findSysroot)
  let env ← importModules #[
    { module := `Atlas },
    { module := target }
  ] {}
  let local_blocks := Atlas.atlasCommentaryExt.getState env
  let imp_blocks := markersFromImports Atlas.atlasCommentaryExt env
  let all_blocks := local_blocks ++ imp_blocks
  -- Same merge story for the retroactive alias edges (`atlas alias …`).
  let local_aliases := Atlas.atlasAliasExt.getState env
  let imp_aliases := markersFromImports Atlas.atlasAliasExt env
  let all_aliases := local_aliases ++ imp_aliases
  IO.eprintln s!"Atlas.Dump: target={target}, found {local_blocks.size} local + {imp_blocks.size} imported = {all_blocks.size} CommentaryBlocks; {all_aliases.size} alias edges"
  -- Build the set of tagged decl names (every external_target across
  -- all commentary blocks). Used as the filter for the "uses" field.
  let tagged : NameSet := all_blocks.foldl (init := {}) fun acc cb =>
    match cb.externalTarget? with
    | some n => acc.insert n
    | none   => acc
  -- Per-block: walk the target, find referenced tagged names AND
  -- collect any retroactive alias edges keyed by this block's
  -- (targetKind, targetNum).
  let json := "[" ++ String.intercalate ","
                  (all_blocks.toList.map fun cb =>
                    let uses := match cb.externalTarget? with
                      | some n => collectReferencedTaggedNames env n tagged
                      | none   => #[]
                    let extras := all_aliases.filterMap fun e =>
                      if e.sourceKind == cb.targetKind ∧ e.sourceNum == cb.targetNum
                      then some e.targetName else none
                    cbJson uses extras cb) ++ "]"
  -- Output dir: respect `ATLAS_BLUEPRINT_DIR` so the Python wrapper can
  -- point the dump at a tmpdir under test isolation. Default is
  -- `blueprint/` relative to cwd.
  let bp ← IO.getEnv "ATLAS_BLUEPRINT_DIR"
  let bpDir := bp.getD "blueprint"
  IO.FS.createDirAll bpDir
  IO.FS.writeFile s!"{bpDir}/commentary.json" json
  IO.eprintln s!"Atlas.Dump: wrote {bpDir}/commentary.json"
  -- Frontmatter (singleton). At most one per project; if absent, emit
  -- a default record so downstream consumers always have something to
  -- parse (`editions: []` signals single-edition mode).
  let local_fms := Atlas.atlasFrontmatterExt.getState env
  let imp_fms := markersFromImports Atlas.atlasFrontmatterExt env
  let all_fms := local_fms ++ imp_fms
  let fm : Atlas.Frontmatter := all_fms[0]?.getD {}
  let editionsJson :=
    "[" ++ (fm.editions.toList.map (fun e => s!"\"{jsonEscape e}\"")
            |> String.intercalate ",") ++ "]"
  let editionMetasJson :=
    let entries := fm.editionMetas.toList.map fun em =>
      let serialsJson :=
        "[" ++ (em.serials.toList.map (fun s => s!"\"{jsonEscape s}\"")
                |> String.intercalate ",") ++ "]"
      "{" ++ String.intercalate "," [
        s!"\"name\":\"{jsonEscape em.name}\"",
        s!"\"serials\":{serialsJson}",
        s!"\"copyright\":\"{jsonEscape em.copyright}\"",
        s!"\"publisher\":\"{jsonEscape em.publisher}\"",
        s!"\"url\":\"{jsonEscape em.url}\""
      ] ++ "}"
    "[" ++ String.intercalate "," entries ++ "]"
  let fmJson :=
    "{" ++ String.intercalate "," [
      s!"\"title\":\"{jsonEscape fm.title}\"",
      s!"\"author\":\"{jsonEscape fm.author}\"",
      s!"\"editions\":{editionsJson}",
      s!"\"default_edition\":\"{jsonEscape fm.defaultEdition}\"",
      s!"\"edition_metas\":{editionMetasJson}"
    ] ++ "}"
  IO.FS.writeFile s!"{bpDir}/frontmatter.json" fmJson
  IO.eprintln s!"Atlas.Dump: wrote {bpDir}/frontmatter.json"

end Atlas.Dump
