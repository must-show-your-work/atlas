/-
DumpV2.lean — minimal v2 commentary dumper for #135's Phase 1 MVP.

Walks Atlas + AtlasTest's environment, collects every CommentaryBlock,
and writes `blueprint/commentary.json` with the v2 schema (including
the `external_target` field). Used to drive ingest.py against atlas's
own test corpus without needing Geometry to be built — useful for
proving out the end-to-end pipeline before pointing it at high-tide.

Run with: `lake exe dumpv2`
-/

import Lean
import Atlas
import AtlasTest

open Lean

namespace DumpV2

/-- Minimal JSON-escape: backslash, quote, newline, tab, return. -/
private def jsonEscape (s : String) : String :=
  s.foldl (init := "") fun acc c =>
    match c with
    | '\\' => acc ++ "\\\\"
    | '"'  => acc ++ "\\\""
    | '\n' => acc ++ "\\n"
    | '\t' => acc ++ "\\t"
    | '\r' => acc ++ "\\r"
    | c    => acc.push c

private def optStr : Option String → String
  | some s => s!"\"{jsonEscape s}\""
  | none   => "null"

/-- Convert one CommentaryBlock to JSON. Mirrors the schema used by
    scripts/DumpDecls.lean's `commentaryBlockJson` but without the
    declByKindNum lookup (this dumper doesn't have access to the full
    atlas decl index). External-target blocks are the primary use case. -/
def cbJson (cb : Atlas.CommentaryBlock) : String :=
  let declStr := match cb.externalTarget? with
    | some n => s!"\"{jsonEscape n.toString}\""
    | none   => "null"
  let extStr := match cb.externalTarget? with
    | some n => s!"\"{jsonEscape n.toString}\""
    | none   => "null"
  let aliasesJson :=
    "[" ++ (cb.aliasList.toList.map (fun n => s!"\"{jsonEscape n.toString}\"")
            |> String.intercalate ",") ++ "]"
  let aliasRefsJson :=
    let entries := cb.aliasRefs.toList.map fun (k, n) =>
      "{\"kind\":\"" ++ jsonEscape k ++ "\",\"num\":\"" ++ jsonEscape n ++ "\"}"
    "[" ++ String.intercalate "," entries ++ "]"
  let tagsJson :=
    "[" ++ (cb.tagList.toList.map (fun t => s!"\"{jsonEscape t}\"")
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
    s!"\"preface\":{optStr cb.bookPreface?}",
    s!"\"notes\":{optStr cb.authorNotes?}",
    s!"\"tags\":{tagsJson}"
  ]
  "{" ++ String.intercalate "," fields.toList ++ "}"

/-- Walk imported entries of an env extension. Copied from
    DumpDecls.lean's `markersFromImports` — `addImportedFn` doesn't
    always merge reliably across module boundaries. -/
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

end DumpV2

def main : IO Unit := do
  initSearchPath (← findSysroot)
  let env ← importModules #[
    { module := `Atlas },
    { module := `AtlasTest }
  ] {}
  let local_blocks := Atlas.atlasCommentaryExt.getState env
  let imp_blocks := DumpV2.markersFromImports Atlas.atlasCommentaryExt env
  let all_blocks := local_blocks ++ imp_blocks
  IO.eprintln s!"DumpV2: found {local_blocks.size} local + {imp_blocks.size} imported = {all_blocks.size} CommentaryBlocks"
  let json := "[" ++ String.intercalate ","
                  (all_blocks.toList.map DumpV2.cbJson) ++ "]"
  IO.FS.createDirAll "blueprint"
  IO.FS.writeFile "blueprint/commentary.json" json
  IO.eprintln s!"Wrote blueprint/commentary.json"
