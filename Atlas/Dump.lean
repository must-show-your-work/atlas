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

/-- JSON for one CommentaryBlock. Emits the v2 schema including
    `external_target`. External-target blocks short-circuit the
    declByKindNum lookup; the target is the resolved name itself. -/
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

/-- Dump all v2 commentary blocks from the given target module's env
    to `blueprint/commentary.json` (relative to cwd). The target
    module determines what's imported; pass the consumer's library
    root (e.g. `HighTide`, `Geometry`, etc.).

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
  IO.eprintln s!"Atlas.Dump: target={target}, found {local_blocks.size} local + {imp_blocks.size} imported = {all_blocks.size} CommentaryBlocks"
  let json := "[" ++ String.intercalate ","
                  (all_blocks.toList.map cbJson) ++ "]"
  IO.FS.createDirAll "blueprint"
  IO.FS.writeFile "blueprint/commentary.json" json
  IO.eprintln s!"Atlas.Dump: wrote blueprint/commentary.json"

end Atlas.Dump
