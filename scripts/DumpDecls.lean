import Lean
import Atlas

/-! Dump every atlas-tagged declaration to `<ATLAS_BLUEPRINT_DIR>/decls.json`.

    Usage:
      lake exe dumpdecls <Target>     # e.g. `Mereology`, `Geometry`, `HighTide`
      ATLAS_TARGET_MODULE=Mereology lake exe dumpdecls

    The target's olean must be already built (the script doesn't run
    `lake build` itself — that's the orchestrator's job). Source files
    are discovered relative to the project root from the directory
    matching the dotted target (e.g. `Mereology` → `Mereology/`).

    Filter scope = atlas tagging. A declaration only appears in the
    output if it carries an `@[atlas …]` attribute (i.e. was introduced
    via the `atlas <kind> …` command in `Atlas.lean`). Untagged
    declarations — Mathlib helpers, structural projections like
    `Collinear.on_line`, compiler-emitted `match_*` / `proof_*` /
    `rec` / `casesOn` stubs — are ignored entirely. This replaces the
    earlier heuristic denylist with a single explicit signal.

    Edge scope = atlas tagging. For each atlas-tagged decl we walk its
    proof/def body, collect referenced constants, and keep only the
    ones that are themselves atlas-tagged. Concretely this means a
    `ref lemma 1.0.31` (which elaborates to the title-named constant
    `Geometry.…«Pointed intersection is symmetric …»`) shows up as a
    dependency edge, while a reference to `Eq.symm` or `tauto` does
    not. -/

namespace DumpDecls

open Lean Meta

/-- Module path of the declaration, e.g. `Geometry.Ch3.Prop.P4`. -/
def declModule? (env : Environment) (name : Name) : Option String := do
  let idx ← env.getModuleIdxFor? name
  let modName := env.allImportedModuleNames[idx]?
  modName.map Name.toString

/-- Convert a module name `Geometry.Ch3.Prop.P4` to a path `Geometry/Ch3/Prop/P4.lean`. -/
def moduleToFile (m : String) : String :=
  m.replace "." "/" ++ ".lean"

/-- Transitive `sorry` detector. Lean factors sorry-bearing subterms into
    `_proof_N` auxiliaries, so a one-shot check on the outer value
    misses sorries that live inside them. -/
partial def hasSorryTransitive
    (env : Environment) (visited : Std.HashSet Name) (name : Name)
    : Std.HashSet Name × Bool := Id.run do
  if visited.contains name then return (visited, false)
  let visited := visited.insert name
  match env.find? name with
  | none => return (visited, false)
  | some info =>
    let exprs : List Expr := match info with
      | .thmInfo  t => [t.value, t.type]
      | .defnInfo d => [d.value, d.type]
      | _ => [info.type]
    let mut visited := visited
    for e in exprs do
      if e.find? (·.isConstOf ``sorryAx) |>.isSome then
        return (visited, true)
      for n in e.getUsedConstants do
        let (v', found) := hasSorryTransitive env visited n
        visited := v'
        if found then return (visited, true)
    return (visited, false)

def hasSorry (env : Environment) (name : Name) : Bool :=
  (hasSorryTransitive env {} name).2

/-- Constants referenced in a decl's body, filtered to only those that
    are themselves atlas-tagged. The atlas tag is the membership signal
    for the graph — non-atlas refs (Mathlib lemmas, projections,
    structural lemmas like `Collinear.on_line`) are dropped on purpose. -/
def atlasDeps (atlasNames : NameSet) (info : ConstantInfo) : List String :=
  let expr := match info with
    | .thmInfo  t => some t.value
    | .defnInfo d => some d.value
    | _ => none
  match expr with
  | none => []
  | some e =>
    e.getUsedConstants.toList
      |>.filter atlasNames.contains
      |>.map Name.toString

/-- Transitive axiom dependencies. Walks the value (and type) of `name`,
    recursively descending into every referenced constant, and collects
    every `axiomInfo` reached. Includes the foundational core
    (`propext`, `Classical.choice`, `Quot.sound`) when transitively
    used, plus `sorryAx` for sorry'd proofs, plus all user-declared
    axioms in scope. -/
partial def axiomDepsTransitive
    (env : Environment) (visited : Std.HashSet Name) (name : Name)
    : Std.HashSet Name × Std.HashSet Name := Id.run do
  if visited.contains name then return (visited, {})
  let visited := visited.insert name
  match env.find? name with
  | none => return (visited, {})
  | some info =>
    let here : Std.HashSet Name := match info with
      | .axiomInfo _ => ({} : Std.HashSet Name).insert name
      | _            => {}
    let exprs : List Expr := match info with
      | .thmInfo  t => [t.value, t.type]
      | .defnInfo d => [d.value, d.type]
      | _           => [info.type]
    let mut visited := visited
    let mut axioms : Std.HashSet Name := here
    for e in exprs do
      for n in e.getUsedConstants do
        let (v', a) := axiomDepsTransitive env visited n
        visited := v'
        for ax in a do
          axioms := axioms.insert ax
    return (visited, axioms)

/-- Number of leading `∀` / `→` binders in a type expression.
    `∀ x : T, ∀ y : U, body` → 2. Used as the decl's "arity". -/
partial def typeArity : Expr → Nat
  | .forallE _ _ body _ => 1 + typeArity body
  | _                   => 0

/-- The applied head constant of the conclusion (under any leading
    `∀` / `→` binders). For `∀ x y, x ≼ y → x ≺ y → C` we strip
    binders, then strip applications, returning `C`'s underlying name.
    For non-Pi types (sort, instance, etc.) the head is the expression
    itself. Returns `Name.anonymous` if the head isn't a constant. -/
partial def conclusionHead : Expr → Name
  | .forallE _ _ body _ => conclusionHead body
  | e =>
    match e.getAppFn with
    | .const n _ => n
    | _          => Name.anonymous

/-- The `extends` parents of a structure / class declaration. Returns
    the parent type-head names (`getParentStructures`-equivalent) for
    structureLike decls; empty otherwise. -/
def extendsParents (env : Environment) (name : Name) : Array Name :=
  match getStructureInfo? env name with
  | none      => #[]
  | some info => info.parentInfo.filterMap (fun p => some p.structName)

/-- Escape for JSON. -/
def jsonEscape (s : String) : String :=
  s.replace "\\" "\\\\"
    |>.replace "\"" "\\\""
    |>.replace "\n" "\\n"
    |>.replace "\r" "\\r"
    |>.replace "\t" "\\t"

/-- Build one JSON record for an atlas-tagged declaration. -/
def buildEntry (env : Environment) (atlasNames : NameSet)
    (name : Name) (info : ConstantInfo) (atlasEntry : Atlas.AtlasEntry) :
    MetaM String := do
  -- Lean's intrinsic decl kind (axiom/def/theorem/opaque). Kept as
  -- `kind` for schema compat with `scripts/schema.cypher` and
  -- `scripts/ingest.py`; the atlas kind is a separate `atlas_kind`
  -- field below.
  let kind := match info with
    | .axiomInfo  _ => "axiom"
    | .defnInfo   _ => "def"
    | .thmInfo    _ => "theorem"
    | .opaqueInfo _ => "opaque"
    | _             => "other"
  let docstring ← findDocString? env name
  let doc := jsonEscape (docstring.getD "")
  let typeRaw := jsonEscape (toString info.type)
  let typePp ← try (·.pretty) <$> ppExpr info.type catch _ => pure (toString info.type)
  let typePpStr := jsonEscape typePp
  let deps := atlasDeps atlasNames info
  let depsJson := "[" ++
    (deps.map (fun d => "\"" ++ d ++ "\"") |> String.intercalate ",") ++ "]"
  let ns := jsonEscape name.getPrefix.toString
  let modOpt := declModule? env name
  let modStr := jsonEscape (modOpt.getD "")
  let fileStr := jsonEscape (modOpt.map moduleToFile |>.getD "")
  let range ← findDeclarationRanges? name
  let (lineStart, lineEnd, colStart, colEnd) :=
    match range with
    | some r => (toString r.range.pos.line, toString r.range.endPos.line,
                 toString r.range.pos.column, toString r.range.endPos.column)
    | none => ("null", "null", "null", "null")
  let sorryFlag := if hasSorry env name then "true" else "false"
  let isProp ← try isProp info.type catch _ => pure false
  let propFlag := if isProp then "true" else "false"
  let nc := if Lean.isNoncomputable env name then "true" else "false"
  -- Mining surfaces #4, #5 (already): file/line/col + docstring.
  -- Mining surface #6: transitive axiom dependencies. Compute once,
  -- emit as a JSON array.
  let axiomNames := (axiomDepsTransitive env {} name).2
  let axiomList := axiomNames.toList.map Name.toString
  let axiomsJson :=
    "[" ++ (axiomList.map (fun s => "\"" ++ jsonEscape s ++ "\"")
            |> String.intercalate ",") ++ "]"
  -- Mining surface #7 v1: structured type-sig pieces.
  let arity := typeArity info.type
  let headName := conclusionHead info.type
  -- Stringify the head; collapse `Name.anonymous` (sort/literal heads,
  -- conclusions that aren't applied constants) to the empty string
  -- so the schema can treat the column as nullable-ish.
  let headStr :=
    if headName == Name.anonymous then "" else jsonEscape headName.toString
  -- Mining surface #9: structure / class `extends` parents.
  let parents := extendsParents env name
  let parentsJson :=
    "[" ++ (parents.toList.map
              (fun n => "\"" ++ jsonEscape n.toString ++ "\"")
            |> String.intercalate ",") ++ "]"
  let fields : Array String := #[
    s!"\"name\":\"{jsonEscape name.toString}\"",
    s!"\"kind\":\"{kind}\"",
    s!"\"atlas_kind\":\"{jsonEscape atlasEntry.kind}\"",
    s!"\"atlas_number\":\"{jsonEscape atlasEntry.number}\"",
    s!"\"atlas_title\":\"{jsonEscape atlasEntry.title}\"",
    s!"\"namespace\":\"{ns}\"",
    s!"\"module\":\"{modStr}\"",
    s!"\"file\":\"{fileStr}\"",
    s!"\"line_start\":{lineStart}",
    s!"\"line_end\":{lineEnd}",
    s!"\"column_start\":{colStart}",
    s!"\"column_end\":{colEnd}",
    s!"\"doc\":\"{doc}\"",
    s!"\"type\":\"{typeRaw}\"",
    s!"\"type_pp\":\"{typePpStr}\"",
    s!"\"has_sorry\":{sorryFlag}",
    s!"\"is_proposition\":{propFlag}",
    s!"\"is_noncomputable\":{nc}",
    s!"\"deps\":{depsJson}",
    s!"\"axiom_deps\":{axiomsJson}",
    s!"\"arity\":{arity}",
    s!"\"head_symbol\":\"{headStr}\"",
    s!"\"extends\":{parentsJson}"
  ]
  return "{" ++ String.intercalate "," fields.toList ++ "}"

/-- Walk imported entries for a `SimplePersistentEnvExtension` and
    return them in source order. Mirrors `Atlas.atlasStateFromImports`
    — `addImportedFn` doesn't always merge reliably across module
    boundaries, so we read each module's entries explicitly. -/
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

/-- JSON for one `QuotingMarker`. -/
def quotingMarkerJson (m : Atlas.QuotingMarker) : String :=
  let stepStr := match m.step? with
    | some n => toString n
    | none   => "null"
  let trailingStr := if m.trailing then "true" else "false"
  let fields : Array String := #[
    s!"\"decl\":\"{jsonEscape m.decl.toString}\"",
    s!"\"module\":\"{jsonEscape m.modName.toString}\"",
    s!"\"file\":\"{jsonEscape (moduleToFile m.modName.toString)}\"",
    s!"\"line\":{m.line}",
    s!"\"column\":{m.column}",
    s!"\"step\":{stepStr}",
    s!"\"text\":\"{jsonEscape m.text}\"",
    s!"\"trailing\":{trailingStr}"
  ]
  "{" ++ String.intercalate "," fields.toList ++ "}"

/-- JSON for one `CommentMarker`. -/
def commentMarkerJson (m : Atlas.CommentMarker) : String :=
  let fields : Array String := #[
    s!"\"decl\":\"{jsonEscape m.decl.toString}\"",
    s!"\"module\":\"{jsonEscape m.modName.toString}\"",
    s!"\"file\":\"{jsonEscape (moduleToFile m.modName.toString)}\"",
    s!"\"line\":{m.line}",
    s!"\"column\":{m.column}",
    s!"\"text\":\"{jsonEscape m.text}\""
  ]
  "{" ++ String.intercalate "," fields.toList ++ "}"

/-- JSON for one `PageBreakMarker`. -/
def pageBreakMarkerJson (m : Atlas.PageBreakMarker) : String :=
  let fields : Array String := #[
    s!"\"decl\":\"{jsonEscape m.decl.toString}\"",
    s!"\"module\":\"{jsonEscape m.modName.toString}\"",
    s!"\"file\":\"{jsonEscape (moduleToFile m.modName.toString)}\"",
    s!"\"line\":{m.line}",
    s!"\"column\":{m.column}"
  ]
  "{" ++ String.intercalate "," fields.toList ++ "}"

/-- JSON for one `InlineMarker` (kind, position, text). The kind field
    is implicit in the bucketing done by `inlineMarkersByKind`; this
    emitter omits it to mirror the per-kind array shape used in
    `markers.json`. -/
def inlineMarkerJson (m : Atlas.InlineMarker) : String :=
  let fields : Array String := #[
    s!"\"decl\":\"{jsonEscape m.decl.toString}\"",
    s!"\"module\":\"{jsonEscape m.modName.toString}\"",
    s!"\"file\":\"{jsonEscape (moduleToFile m.modName.toString)}\"",
    s!"\"line\":{m.line}",
    s!"\"column\":{m.column}",
    s!"\"text\":\"{jsonEscape m.text}\""
  ]
  "{" ++ String.intercalate "," fields.toList ++ "}"

/-- Bucket inline markers by kind, returning the per-kind subarray. -/
def inlineMarkersOfKind (markers : Array Atlas.InlineMarker) (kind : Name)
    : Array Atlas.InlineMarker :=
  markers.filter (fun m => m.kind == kind)

/-- JSON-encode an `Option String` as a JSON string or `null`. -/
def optStr (s? : Option String) : String :=
  match s? with
  | some s => s!"\"{jsonEscape s}\""
  | none   => "null"

/-- JSON for one `CommentaryBlock`, with target decl resolved via
    the atlas state. `targetKind` / `targetNum` are looked up; the
    resulting decl name (or names, in the paired-decl case) is
    emitted as `decl`. Mirrors `Atlas.Dump.cbJson` so the JSON shape
    stays canonical across both writers; keep them in sync. -/
def commentaryBlockJson (declByKindNum : String → List Name) (cb : Atlas.CommentaryBlock)
    : String :=
  -- v2 #135: when externalTarget? is set, the commentary targets a bare Lean
  -- ident (mathlib / core / third-party). Bypass the (kind, num) lookup and
  -- emit the resolved name directly.
  let declStr := match cb.externalTarget? with
    | some n => s!"\"{jsonEscape n.toString}\""
    | none =>
      let key := cb.targetKind ++ "/" ++ cb.targetNum
      let hits := declByKindNum key
      match hits with
      | []     => "null"
      | [n]    => s!"\"{jsonEscape n.toString}\""
      | _      =>
        -- Paired decls or other multi-match. Emit the array; the viewer
        -- can warn or pick. 1:1-by-ref is the design, so the user should
        -- resolve this at the source.
        "[" ++ (hits.map (fun (n : Name) => s!"\"{jsonEscape n.toString}\"")
                |> String.intercalate ",") ++ "]"
  let externalTargetStr := match cb.externalTarget? with
    | some n => s!"\"{jsonEscape n.toString}\""
    | none   => "null"
  let aliasesJson :=
    "[" ++ (cb.aliasList.toList.map (fun n => s!"\"{jsonEscape n.toString}\"")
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
  -- Natural complexes (Phase 5): each decl is a member of every
  -- proper prefix of its atlas num (`1.2.B.a` → `1.2.B`, `1.2`, `1`).
  let complexPathJson :=
    match cb.externalTarget? with
    | some _ => "[]"
    | none =>
      let segs := cb.targetNum.splitOn "."
      let n := segs.length
      let prefixes : List String := (List.range (n - 1)).map fun i =>
        (segs.take (i + 1) |> String.intercalate ".")
      "[" ++ String.intercalate "," (prefixes.map fun p => s!"\"{jsonEscape p}\"") ++ "]"
  let tagsJson :=
    "[" ++ (cb.tagList.toList.map (fun t => s!"\"{jsonEscape t}\"")
            |> String.intercalate ",") ++ "]"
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
  let fields : Array String := #[
    s!"\"target_kind\":\"{jsonEscape cb.targetKind}\"",
    s!"\"target_num\":\"{jsonEscape cb.targetNum}\"",
    s!"\"external_target\":{externalTargetStr}",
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
    s!"\"suppressed\":{if cb.suppressed then "true" else "false"}"
  ]
  "{" ++ String.intercalate "," fields.toList ++ "}"

/-- Walk imported entries of the commentary extension, return a flat
    array of all `CommentaryBlock`s across modules. -/
def commentaryBlocksFromImports (env : Environment) : Array Atlas.CommentaryBlock :=
  markersFromImports Atlas.atlasCommentaryExt env

/-- Every `<root>/**/*.lean` we can find with a built `.olean`. Used
    to import work-in-progress files that aren't transitively reached
    from the umbrella `<root>.lean` yet but have nonetheless been
    compiled. `root` is a relative directory path (e.g. `"Mereology"`
    or `"Geometry"`). -/
partial def discoverModulesUnder (root : String) : IO (Array Name) := do
  let mut out : Array Name := #[]
  -- Caller may pass a directory that doesn't exist (target with no
  -- sub-modules, only a single umbrella file). Treat as empty.
  if !(← System.FilePath.pathExists root) then return out
  let entries ← System.FilePath.readDir root
  for entry in entries do
    let path := entry.path
    if (← path.isDir) then
      out := out ++ (← discoverModulesUnder path.toString)
    else if path.extension == some "lean" then
      let rel := path.toString
      let cleaned := if rel.startsWith "./" then rel.drop 2 else rel
      let withoutExt := if cleaned.endsWith ".lean" then cleaned.dropEnd 5 else cleaned
      let dotted := withoutExt.replace "/" "."
      out := out.push dotted.toName
  return out

end DumpDecls

open Lean Meta DumpDecls

def main (args : List String) : IO Unit := do
  -- Target module: from CLI arg, else `ATLAS_TARGET_MODULE` env, else error.
  let target ← match args with
    | [t] => pure t
    | []  =>
      match (← IO.getEnv "ATLAS_TARGET_MODULE") with
      | some t => pure t
      | none   =>
        IO.eprintln "dumpdecls: missing target module — pass as argv[0] or set ATLAS_TARGET_MODULE"
        IO.Process.exit 2
    | _ =>
      IO.eprintln "dumpdecls: too many arguments — expected single target module"
      IO.Process.exit 2
  let targetName : Name := target.toName
  -- Source dir convention: a target `Foo.Bar` lives under `Foo/Bar/`.
  let targetDir := target.replace "." "/"
  -- Output dir: respect `ATLAS_BLUEPRINT_DIR`, fall back to `blueprint/`.
  let bpDir := (← IO.getEnv "ATLAS_BLUEPRINT_DIR").getD "blueprint"
  initSearchPath (← findSysroot)
  let discovered ← discoverModulesUnder targetDir
  let oleanRoot := ".lake/build/lib/lean"
  let buildable ← discovered.filterM fun n => do
    let p := s!"{oleanRoot}/{n.toString.replace "." "/"}.olean"
    return (← System.FilePath.pathExists p)
  let imports : Array Import :=
    (#[{ module := targetName }] : Array Import) ++
    buildable.map fun n => { module := n : Import }
  let env ← importModules imports {}
  -- Merge the current and imported atlas state into a single
  -- `NameMap AtlasEntry`. (`addImportedFn` is unreliable across module
  -- boundaries, hence the manual `getModuleEntries` walk in
  -- `Atlas.atlasStateFromImports`.)
  let importedSt := Atlas.atlasStateFromImports env
  let liveSt     := Atlas.atlasExt.getState env
  let byName : NameMap Atlas.AtlasEntry :=
    importedSt.byName.foldl (init := liveSt.byName) fun acc n e =>
      match acc.find? n with
      | some _ => acc
      | none   => acc.insert n e
  let atlasNames : NameSet :=
    byName.foldl (init := {}) fun acc n _ => acc.insert n
  -- One entry per atlas-tagged decl, in stable name order.
  let entriesIn : Array (Name × Atlas.AtlasEntry) :=
    byName.toArray.qsort (fun (a, _) (b, _) => a.toString < b.toString)
  let coreCtx : Core.Context := { fileName := "<dumpdecls>", fileMap := default }
  let coreState : Core.State := { env := env }
  let metaAction : MetaM (Array String) := do
    let mut entries : Array String := #[]
    for (name, atlasEntry) in entriesIn do
      match env.find? name with
      | none => continue   -- atlas tag references a name that no longer resolves
      | some info =>
        entries := entries.push (← buildEntry env atlasNames name info atlasEntry)
    return entries
  let (entries, _) ← metaAction.run'.toIO coreCtx coreState
  let json := "[\n" ++ String.intercalate ",\n" entries.toList ++ "\n]"
  IO.FS.createDirAll bpDir
  IO.FS.writeFile s!"{bpDir}/decls.json" json
  IO.eprintln s!"Wrote {entries.size} atlas-tagged declarations to {bpDir}/decls.json"
  -- Inline commentary markers: `quoting`, `comment`, `page break`.
  -- Walk imported entries explicitly (mirrors the atlas decls walk
  -- above). Combine all three into `blueprint/markers.json` since the
  -- viewer reads them together for side-by-side rendering.
  let quotingMarkers := markersFromImports Atlas.atlasQuotingExt env
                      ++ Atlas.atlasQuotingExt.getState env
  let commentMarkers := markersFromImports Atlas.atlasCommentExt env
                      ++ Atlas.atlasCommentExt.getState env
  let pageBreakMarkers := markersFromImports Atlas.atlasPageBreakExt env
                        ++ Atlas.atlasPageBreakExt.getState env
  -- Extended inline markers — `idea`, `intuition`, `motivation`,
  -- `caution`, `aside`, `cf`, `todo`, `fixme`, `detail`. All flow
  -- through one extension and get bucketed by `kind` at emit time.
  let inlineMarkers := markersFromImports Atlas.atlasInlineMarkerExt env
                     ++ Atlas.atlasInlineMarkerExt.getState env
  let quotingJson :=
    "[\n" ++ String.intercalate ",\n" (quotingMarkers.map quotingMarkerJson).toList ++ "\n]"
  let commentJson :=
    "[\n" ++ String.intercalate ",\n" (commentMarkers.map commentMarkerJson).toList ++ "\n]"
  let pageBreakJson :=
    "[\n" ++ String.intercalate ",\n" (pageBreakMarkers.map pageBreakMarkerJson).toList ++ "\n]"
  let kindArrayJson (kind : Name) : String :=
    let bucket := inlineMarkersOfKind inlineMarkers kind
    "[\n" ++ String.intercalate ",\n" (bucket.map inlineMarkerJson).toList ++ "\n]"
  let markersJson :=
    "{\n  \"quoting\": " ++ quotingJson ++
    ",\n  \"comment\": " ++ commentJson ++
    ",\n  \"page_break\": " ++ pageBreakJson ++
    ",\n  \"idea\": " ++ kindArrayJson `idea ++
    ",\n  \"intuition\": " ++ kindArrayJson `intuition ++
    ",\n  \"motivation\": " ++ kindArrayJson `motivation ++
    ",\n  \"caution\": " ++ kindArrayJson `caution ++
    ",\n  \"aside\": " ++ kindArrayJson `aside ++
    ",\n  \"cf\": " ++ kindArrayJson `cf ++
    ",\n  \"todo\": " ++ kindArrayJson `todo ++
    ",\n  \"fixme\": " ++ kindArrayJson `fixme ++
    ",\n  \"detail\": " ++ kindArrayJson `detail ++
    "\n}"
  IO.FS.writeFile s!"{bpDir}/markers.json" markersJson
  IO.eprintln s!"Wrote {quotingMarkers.size} quoting / {commentMarkers.size} comment / {pageBreakMarkers.size} page-break / {inlineMarkers.size} inline markers to {bpDir}/markers.json"
  -- Commentary blocks (per-decl atlas metadata). Target resolved
  -- here by walking the merged atlas state.
  let commentaryBlocks :=
    commentaryBlocksFromImports env ++ Atlas.atlasCommentaryExt.getState env
  let declByKindNum : String → List Name := fun key =>
    let liveSt     := Atlas.atlasExt.getState env
    let importedSt := Atlas.atlasStateFromImports env
    let liveNs := liveSt.byKindNumber.get? key |>.getD []
    let impNs  := importedSt.byKindNumber.get? key |>.getD []
    -- de-dup
    liveNs ++ impNs.filter (fun n => !liveNs.contains n)
  let commentaryJson :=
    "[\n" ++ String.intercalate ",\n"
              ((commentaryBlocks.map (commentaryBlockJson declByKindNum)).toList)
            ++ "\n]"
  IO.FS.writeFile s!"{bpDir}/commentary.json" commentaryJson
  IO.eprintln s!"Wrote {commentaryBlocks.size} commentary blocks to {bpDir}/commentary.json"
  -- Frontmatter (singleton; default record if no `atlas frontmatter`
  -- block was declared in the target project).
  let local_fms := Atlas.atlasFrontmatterExt.getState env
  let imp_fms := markersFromImports Atlas.atlasFrontmatterExt env
  let all_fms := local_fms ++ imp_fms
  let fm : Atlas.Frontmatter := all_fms[0]?.getD {}
  let editionsJsonFm :=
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
      s!"\"editions\":{editionsJsonFm}",
      s!"\"default_edition\":\"{jsonEscape fm.defaultEdition}\"",
      s!"\"edition_metas\":{editionMetasJson}"
    ] ++ "}"
  IO.FS.writeFile s!"{bpDir}/frontmatter.json" fmJson
  IO.eprintln s!"Wrote frontmatter to {bpDir}/frontmatter.json"
