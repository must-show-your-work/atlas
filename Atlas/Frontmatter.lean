/-
Atlas/Frontmatter.lean — project-level metadata (atlas frontmatter).

Declares the `atlas frontmatter` top-level command. Stores book-level
metadata (title, author, editions list, default edition) in a
SimplePersistentEnvExtension; emitted to `blueprint/frontmatter.json`
by the dumper.

Single-edition projects don't need this block — they have one implicit
edition named `"default"`. The command exists for multi-edition
projects (e.g. Vakil's Rising Sea: pdf + print) so the viewer can
relabel atlas numbers per edition and grey out entries that are
absent in a given edition. See shed/EDITIONS_PLAN.md.
-/

import Lean

open Lean Elab Command

namespace Atlas

/-- Per-edition metadata block. Attached to an edition by name; the
    edition name must appear in the parent `Frontmatter.editions` list.
    `serials` collects identifying numbers (ISBN, LCCN, DOI, etc.) as
    plain strings for now — eventual parsing into `(kind, value)`
    pairs is on the roadmap. The other fields are open strings for
    flexibility; consumers (cartograph) render them as plain text. -/
structure EditionMeta where
  name      : String := ""
  serials   : Array String := #[]
  copyright : String       := ""
  publisher : String       := ""
  url       : String       := ""
  deriving Inhabited

/-- Book-level metadata. A project declares this once (or not at all,
    in which case the implicit single-edition default applies). -/
structure Frontmatter where
  title          : String := ""
  author         : String := ""
  editions       : Array String := #[]
  defaultEdition : String := ""
  /-- Per-edition metadata, populated from `edition "<name>" …` blocks
      inside the frontmatter. Order matches source order; lookup by
      `name`. May be partial — editions without an `edition` block
      just don't appear here. -/
  editionMetas   : Array EditionMeta := #[]
  deriving Inhabited

/-- The environment extension stores at most one Frontmatter per
    project. Multiple `atlas frontmatter` blocks would be a user error;
    the elaborator rejects re-declaration. -/
initialize atlasFrontmatterExt :
    SimplePersistentEnvExtension Frontmatter (Array Frontmatter) ←
  registerSimplePersistentEnvExtension {
    name := `Atlas.atlasFrontmatterExt
    addEntryFn    := fun acc fm => acc.push fm
    addImportedFn := fun arr => arr.foldl (init := #[]) (· ++ ·)
  }

declare_syntax_cat atlasFrontmatterField
declare_syntax_cat atlasEditionField

scoped syntax (name := fmTitle)
  "title" str : atlasFrontmatterField
scoped syntax (name := fmAuthor)
  "author" str : atlasFrontmatterField

-- Fields inside an `edition "<name>" …` block. Each is one-and-done
-- per edition block; the elaborator enforces uniqueness. `default`
-- is a bare-keyword marker — exactly one edition block per
-- frontmatter may carry it.
scoped syntax (name := edDefault)
  "default" : atlasEditionField
scoped syntax (name := edSerials)
  "serials" "[" str* "]" : atlasEditionField
scoped syntax (name := edCopyright)
  "copyright" str : atlasEditionField
scoped syntax (name := edPublisher)
  "publisher" str : atlasEditionField
scoped syntax (name := edUrl)
  "url" str : atlasEditionField

-- `edition "<name>"` block declares one edition. The set of editions
-- AND the default-edition selection are derived from these blocks —
-- there's no separate `editions [...]` list. Each block name must
-- be unique within the frontmatter. Mark one as default with the
-- bare `default` keyword inside the block.
scoped syntax (name := fmEdition)
  "edition" str (ppLine atlasEditionField)* : atlasFrontmatterField

/-- The top-level `atlas frontmatter` command. -/
scoped syntax (name := atlasFrontmatter)
  "atlas" "frontmatter" (ppLine atlasFrontmatterField)* : command

@[command_elab atlasFrontmatter]
def elabAtlasFrontmatter : CommandElab := fun stx => do
  -- Reject re-declaration: at most one frontmatter per project.
  let state := atlasFrontmatterExt.getState (← getEnv)
  if state.size > 0 then
    throwErrorAt stx
      "atlas frontmatter: already declared earlier in this project — only one frontmatter block per atlas project"
  let fields := stx[2].getArgs
  -- Local vars shadow the scoped keywords (`title`, `author`,
  -- `editions`, `default`) — use underscore-prefixed names to dodge
  -- the parser's reserved-token complaint inside `namespace Atlas`.
  let mut _title          : String := ""
  let mut _author         : String := ""
  let mut _editionMetas   : Array EditionMeta := #[]
  -- Default-edition name, derived from whichever block carries the
  -- bare `default` keyword. At most one block may declare default;
  -- if none does, the first declared edition wins as a fallback.
  let mut _defaultEdition : String := ""
  let mut sawTitle  : Bool := false
  let mut sawAuthor : Bool := false
  for fld in fields do
    match fld with
    | `(atlasFrontmatterField| title $s:str) =>
      if sawTitle then
        throwErrorAt fld "atlas frontmatter: `title` already set"
      sawTitle := true
      _title := s.getString
    | `(atlasFrontmatterField| author $s:str) =>
      if sawAuthor then
        throwErrorAt fld "atlas frontmatter: `author` already set"
      sawAuthor := true
      _author := s.getString
    | `(atlasFrontmatterField| edition $nameStx:str $edFields:atlasEditionField*) => do
      let edName := nameStx.getString
      -- Reject duplicate `edition "<name>"` blocks (would otherwise
      -- produce two entries with the same name, silently shadowing).
      if _editionMetas.any (·.name == edName) then
        throwErrorAt nameStx
          s!"atlas frontmatter: duplicate `edition \"{edName}\"` block"
      let mut _serials   : Array String := #[]
      let mut _copyright : String := ""
      let mut _publisher : String := ""
      let mut _url       : String := ""
      let mut sawDefault   : Bool := false
      let mut sawSerials   : Bool := false
      let mut sawCopyright : Bool := false
      let mut sawPublisher : Bool := false
      let mut sawUrl       : Bool := false
      for efld in edFields do
        match efld with
        | `(atlasEditionField| default) =>
          if sawDefault then
            throwErrorAt efld
              s!"atlas frontmatter edition '{edName}': `default` already set"
          sawDefault := true
          if _defaultEdition != "" && _defaultEdition != edName then
            throwErrorAt efld
              s!"atlas frontmatter: `default` declared on both '{_defaultEdition}' and '{edName}' — only one edition may be default"
          _defaultEdition := edName
        | `(atlasEditionField| serials [ $ss* ]) =>
          if sawSerials then
            throwErrorAt efld
              s!"atlas frontmatter edition '{edName}': `serials` already set"
          sawSerials := true
          for s in ss do
            _serials := _serials.push s.getString
        | `(atlasEditionField| copyright $s:str) =>
          if sawCopyright then
            throwErrorAt efld
              s!"atlas frontmatter edition '{edName}': `copyright` already set"
          sawCopyright := true
          _copyright := s.getString
        | `(atlasEditionField| publisher $s:str) =>
          if sawPublisher then
            throwErrorAt efld
              s!"atlas frontmatter edition '{edName}': `publisher` already set"
          sawPublisher := true
          _publisher := s.getString
        | `(atlasEditionField| url $s:str) =>
          if sawUrl then
            throwErrorAt efld
              s!"atlas frontmatter edition '{edName}': `url` already set"
          sawUrl := true
          _url := s.getString
        | _ =>
          throwErrorAt efld
            s!"atlas frontmatter edition '{edName}': unrecognized field"
      _editionMetas := _editionMetas.push
        ⟨edName, _serials, _copyright, _publisher, _url⟩
    | _ => throwErrorAt fld "atlas frontmatter: unrecognized field"
  -- Derive the editions list (names, in source order) from the
  -- declared blocks. No-blocks → empty list → single-edition mode.
  let _editions : Array String := _editionMetas.map (·.name)
  -- If no block declared `default`, fall back to the first one.
  if _defaultEdition == "" && _editions.size > 0 then
    _defaultEdition := _editions[0]!
  -- Anonymous-constructor avoids the scoped-keyword collision on
  -- `title`/`author`/`editions` field names inside `namespace Atlas`.
  let fm : Frontmatter :=
    ⟨_title, _author, _editions, _defaultEdition, _editionMetas⟩
  modifyEnv (atlasFrontmatterExt.addEntry · fm)

end Atlas
