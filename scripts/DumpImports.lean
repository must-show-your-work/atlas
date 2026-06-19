import Lean

/-! Dump module-level import edges to `<ATLAS_BLUEPRINT_DIR>/modules.json`.

    Usage:
      lake exe dumpimports <Target>    # e.g. `Mereology`, `Geometry`
      ATLAS_TARGET_MODULE=Mereology lake exe dumpimports

    Filters modules + import edges to those whose name starts with the
    target (e.g. `Mereology.Ch1`, `Mereology.Ch5.…`). Mirrors the
    target-scoping in `DumpDecls.lean`. -/

/-- Convert a module name `Foo.Bar.Baz` to a path `Foo/Bar/Baz.lean`. -/
def moduleToFile (m : String) : String :=
  m.replace "." "/" ++ ".lean"

/-- Escape for JSON. -/
def jsonEscape (s : String) : String :=
  s.replace "\\" "\\\\"
    |>.replace "\"" "\\\""
    |>.replace "\n" "\\n"

/-- Discover every `<root>/**/*.lean` file and convert each to its module name.
    `root` is a relative directory path (e.g. `"Mereology"` or `"Geometry"`).
    Used to populate the import list so dump includes work-in-progress files
    not transitively reached from the umbrella module yet. -/
partial def discoverModulesUnder (root : String) : IO (Array Lean.Name) := do
  let mut out : Array Lean.Name := #[]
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

open Lean in
def main (args : List String) : IO Unit := do
  let target ← match args with
    | [t] => pure t
    | []  =>
      match (← IO.getEnv "ATLAS_TARGET_MODULE") with
      | some t => pure t
      | none   =>
        IO.eprintln "dumpimports: missing target module — pass as argv[0] or set ATLAS_TARGET_MODULE"
        IO.Process.exit 2
    | _ =>
      IO.eprintln "dumpimports: too many arguments — expected single target module"
      IO.Process.exit 2
  let targetName : Name := target.toName
  let targetDir := target.replace "." "/"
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
  -- For each module under the target prefix, emit its direct (level-1)
  -- imports filtered to other modules under that same prefix.
  let mut entries : Array String := #[]
  for i in [0 : env.allImportedModuleNames.size] do
    let modName := env.allImportedModuleNames[i]!
    let modStr := modName.toString
    if !modStr.startsWith target then continue
    let imports := env.header.moduleData[i]!.imports
    let importedNames : Array String := imports.filterMap fun imp =>
      let s := imp.module.toString
      if s.startsWith target then some s else none
    let importsJson :=
      "[" ++ (importedNames.toList.map (fun s => s!"\"{s}\"") |> String.intercalate ",") ++ "]"
    let entry := String.intercalate "," [
      s!"\"name\":\"{jsonEscape modStr}\"",
      s!"\"file\":\"{jsonEscape (moduleToFile modStr)}\"",
      s!"\"imports\":{importsJson}"
    ]
    entries := entries.push ("{" ++ entry ++ "}")
  let json := "[\n" ++ String.intercalate ",\n" entries.toList ++ "\n]"
  IO.FS.createDirAll bpDir
  IO.FS.writeFile s!"{bpDir}/modules.json" json
  IO.eprintln s!"Wrote {entries.size} modules to {bpDir}/modules.json"
