/-
Atlas/Commentary.lean — `atlas commentary := by …` block.

Top-level command (NOT a tactic): a `:= by` layout re-using Lean's
parser for sequential statement parsing, where each "tactic" is one
field setter. Stores per-decl metadata that doesn't fit on the decl
signature: `ref` (required target), `page` / `pages`, `name`,
`aliases [...]`, `preface`, `notes`, `tags [...]`.

Resolved to a target decl at dump time (`scripts/DumpDecls.lean`),
not at elab time — so commentary blocks can appear *before* their
target's `atlas <kind> N` decl.

Two-namespace structure here mirrors the original layout: the
`scoped syntax` field declarations need to be inside `namespace Atlas`,
then the `command_elab` is registered in a second `namespace Atlas`
block. Don't merge — the scoped tokens won't bind correctly otherwise.

Depends on `Atlas/Basic.lean` (atlasExt for dump-time lookup),
`Atlas/Number.lean` (`atlasNumLit` parser + `atlasNumToString?` extraction).
-/

import Lean
import Atlas.Basic
import Atlas.Number
import Atlas.Figure

open Lean Elab Command Server ProofWidgets

namespace Atlas

/-! ## Commentary block: `atlas commentary := by …`

Top-level metadata holder per atlas decl. Tactic-block-style layout
(re-uses Lean's parser for sequential statement parsing without an
actual proof obligation). Each "tactic" inside is one field setter.

```
atlas commentary := by
  ref proposition 3.4
  page 131                       -- or `pages 109..113`
  name "Line separation property"
  aliases [Line.separation, P3_4_via_betweenness]
  preface "If C - A - B and l is the line through A, B, and C, …"
  notes "Editorial commentary about the structure of this proof."
  tags ["separation", "B-3", "ray"]
```

The fields can appear in any order; only `ref` is required. The
viewer reads commentary out of `blueprint/commentary.json` (or
merged into the existing markers/decls dump) and renders the
metadata on the corresponding card.
-/

/-- A commentary block's resolved contents. One per `atlas commentary`.
    Field names deliberately avoid the syntax keywords (`name`,
    `aliases`, `notes`, `preface`, `tags`, `page`, `pages`) since
    declaring those as `syntax` tokens reserves them at the parser
    level and shadows struct-field LHS in literal initialization.

    The target is stored as `(targetKind, targetNum)` rather than
    a resolved `decl : Name` so commentary blocks can appear *before*
    their target's `atlas <kind> N` decl. Resolution happens at dump
    time (DumpDecls walks atlas state and pairs each commentary to
    its target decl). Each ref is intended 1:1 — if `(kind, num)`
    resolves to multiple decls at dump time (paired propositions),
    that's an error the user resolves by being more specific. -/
structure CommentaryBlock where
  targetKind  : String            -- e.g. "proposition"; "external" when externalTarget? is set
  targetNum   : String            -- e.g. "3.4"; the fully-qualified name string when external
  -- When set, the block targets a bare Lean identifier (mathlib /
  -- Lean core / third-party). Set by `atlas commentary for <ident>`
  -- form (#135 / Phase 1 of v2). The `(targetKind, targetNum)` pair
  -- is "external" / `name.toString` in that case so the existing
  -- dump-time keyed lookup still works.
  externalTarget? : Option Name := none
  bookPage?   : Option String     -- "131" (single page) or first of a range
  bookEnd?    : Option String     -- set when `pages 109..113` form was used
  displayName?: Option String     -- long-form title; viewer prefers this over decl title
  aliasList   : Array Name        -- alternate identifier names for the decl
  -- `(kind, num)` cross-links to OTHER atlas decls — e.g. proposition 3.5
  -- aliasing its corresponding student exercise. Rendered as link chips
  -- in the viewer (separate visual treatment from `aliasList`).
  aliasRefs   : Array (String × String) := #[]
  -- Set when this decl is an `alternate := by …` of another result
  -- (Phase 4 / #139). The `(kind, num)` pair points at the canonical
  -- result; the dumper emits an `alternate_of` edge so the viewer can
  -- color-code alternates distinct from sub-results / aliases.
  alternateOf?: Option (String × String) := none
  -- Source line range of the inner `result <num> := body` (or
  -- `alternate := body`) clause within a multi-result `claims := by`
  -- block. Set from the original syntax range so cartograph can
  -- slice the proof source to JUST this sub-result's body
  -- (`findDeclarationRanges?` on the synthesized decl reports the
  -- OUTER theorem's whole range, which is too coarse — see F1).
  -- None when this commentary isn't a sub-result / alternate.
  resultLineStart? : Option Nat := none
  resultLineEnd?   : Option Nat := none
  -- Per-edition relabeling: `(edition, number)` pairs from `also "<E>"
  -- := "<N>"` clauses. Single-edition projects (no `atlas frontmatter`
  -- block) leave this empty; viewers fall back to the canonical
  -- `targetNum`. See shed/EDITIONS_PLAN.md.
  alsoNumbers : Array (String × String) := #[]
  -- Editions this decl is absent in (from `absent in [...]` clauses).
  -- Viewers grey out (or hide) rows under those editions.
  absentIn    : Array String := #[]
  bookPreface?: Option String     -- book statement / intro, free-form prose
  authorNotes?: Option String     -- editorial decl-level notes
  tagList     : Array String      -- cross-cutting category tags
  -- `suppressed := true` (set by the `suppress` keyword) marks the
  -- decl for default-hide in graph / TOC viewers. Used for
  -- arrangement-theory boilerplate and other Lean machinery the book
  -- reader doesn't need to encounter. The decl itself stays in the env
  -- and in the dump JSON; downstream views just filter it out unless
  -- the user opts in (future "show suppressed" toggle).
  --
  -- Field name is `suppressed` (past tense), not `suppress`, because
  -- the latter is now a scoped keyword token in
  -- `atlasCommentaryField`; using it as a struct field name confuses
  -- Lean's parser inside struct literals.
  suppressed  : Bool := false
  deriving Inhabited

-- State stores all commentary blocks in source order. Lookup by
-- target decl happens at dump time (since commentary may appear
-- before its target's `atlas <kind> N` decl, we can't resolve eagerly).
initialize atlasCommentaryExt :
    SimplePersistentEnvExtension CommentaryBlock (Array CommentaryBlock) ←
  registerArrayExt `Atlas.atlasCommentaryExt

/-- Retroactively-added alias edge created by the standalone
    `atlas alias <kind> <num> => <ident>` command. The source CommentaryBlock
    is set at decl time and immutable; alias edges accumulate here so the
    dump can merge them into the source's effective aliasList output. -/
structure AliasEdge where
  sourceKind   : String   -- atlas kind of source decl (e.g. "lemma")
  sourceNum    : String   -- atlas number of source decl
  targetName   : Name     -- the user-given Lean ident the alias was wired to
  deriving Inhabited

initialize atlasAliasExt :
    SimplePersistentEnvExtension AliasEdge (Array AliasEdge) ←
  registerArrayExt `Atlas.atlasAliasExt

-- Field-grammar for the commentary block. A separate syntax category
-- AND `scoped` so the field keywords don't pollute global identifiers.
--
-- `scoped` means the tokens (`name`, `aliases`, `notes`, `tags`,
-- `preface`, `page`, `pages`) are only reserved when `Atlas` is open
-- — otherwise files that use `let tags := …` as variable names blow
-- up. Users of `atlas commentary` need `open Atlas` in scope (or do
-- `open Atlas in atlas commentary := by …`).
declare_syntax_cat atlasCommentaryField

scoped syntax (name := acRef)     "ref"     rawIdent atlasNumLit  : atlasCommentaryField
-- `via` as a surface alias of `ref` in commentary blocks, mirroring
-- the term-position alias in `Atlas/Via.lean`. Lets the corpus stay
-- consistent on one citation keyword.
scoped syntax (name := acVia)     "via"     rawIdent atlasNumLit  : atlasCommentaryField
scoped syntax (name := acPage)    "page"    num                : atlasCommentaryField
scoped syntax (name := acPages)   "pages"   num ".." num       : atlasCommentaryField
scoped syntax (name := acName)    "name"    str                : atlasCommentaryField
-- An `aliases` list entry can be either:
--   * a bare ident (the legacy short-name channel: `Line.separation`)
--   * an atlas cross-ref of shape `<kind> <atlasNumLit>` (e.g.
--     `exercise 3.Review.3.c`) — links to another atlas decl.
-- The category dispatcher's `peekToken` always sees an `ident` here
-- (either the short name or the kind keyword), so the tokenizer trap
-- isn't an issue inside aliases.
declare_syntax_cat aliasEntry
scoped syntax (name := aliasEntryRef)   rawIdent atlasNumLit : aliasEntry
scoped syntax (name := aliasEntryIdent) ident                : aliasEntry

scoped syntax (name := acAliases) "aliases" "[" aliasEntry,* "]" : atlasCommentaryField
scoped syntax (name := acPreface) "preface" str                : atlasCommentaryField
scoped syntax (name := acNotes)   "notes"   str                : atlasCommentaryField
scoped syntax (name := acTags)    "tags"    "[" str,* "]"      : atlasCommentaryField
-- `suppress` marks the commentary's target decl as one the graph /
-- TOC viewers should omit by default. Used for arrangement-theory
-- boilerplate and other Lean machinery that a reader of the book
-- wouldn't expect to encounter as a top-level theorem. Bare keyword:
-- no argument needed.
scoped syntax (name := acSuppress) "suppress" : atlasCommentaryField
-- `also "<edition>" := "<atlas-number>"` — per-edition relabel.
-- Multiple `also` clauses allowed (one per edition the decl appears
-- in under a different number). See shed/EDITIONS_PLAN.md.
scoped syntax (name := acAlso) "also" str ":=" str : atlasCommentaryField
-- `absent in [<edition>, ...]` — this decl doesn't appear in those
-- editions at all. One-and-done at the decl level (lists are
-- combined explicitly to keep authorial intent visible).
scoped syntax (name := acAbsentIn) "absent" "in" "[" str,* "]" : atlasCommentaryField
-- Nested figure block: each `figure := by …` declares one figure with
-- its own metadata. Multiple blocks per commentary are allowed and the
-- viewer's flip-through widget cycles between them.
scoped syntax (name := acFigure)
  "figure" ":=" "by" (ppLine atlasFigureField)*                 : atlasCommentaryField

-- Top-level command. `:= by` is purely cosmetic — re-uses Lean's
-- visual idiom for "indented block of statements." There's no actual
-- `by` tactic block being parsed; we declare the literal tokens and
-- then a list of our own field-category statements.
--
-- `(for <ident>)?` is the optional external-target discriminator
-- (v2 #135). When present, the commentary attaches to a pre-existing
-- Lean decl named directly by `<ident>` — mathlib, Lean core, third-
-- party — rather than to a `(kind, num)`-tagged atlas decl. The
-- `ref` / `via` field then becomes forbidden inside the body (the
-- target is fully specified by `for <ident>`).
-- The atlas commentary form. v2 hard-cut from the v1 `(kind, num)`-
-- targeted form: commentary now ALWAYS targets a bare Lean ident
-- (mathlib, Lean core, third-party, or another atlas-emitted decl
-- referenced by its Lean name). The `ref` / `via` fields are gone.
scoped syntax (name := atlasCommentary)
  "atlas" "commentary" "for" ident ":=" "by" (ppLine atlasCommentaryField)* : command

end Atlas


namespace Atlas

/-- Convert an `atlasNumLit` syntax to its canonical string key, throwing
in the surrounding CommandElab context on malformed input. -/
private def atlasNumToStringCmt (num : Syntax) : CommandElabM String :=
  match atlasNumToString? num with
  | some s => pure s
  | none   => throwError "atlas commentary: malformed number reference"

open Lean Elab Command in
@[command_elab atlasCommentary]
def elabAtlasCommentary : CommandElab := fun stx => do
  -- stx layout: "atlas" "commentary" "for" <ident> ":=" "by" <fields>*
  --             [0]      [1]          [2]   [3]     [4]   [5]  [6]
  let identStx := stx[3]
  let rawName := identStx.getId
  let env ← getEnv
  let resolvedName ←
    if env.contains rawName then
      pure rawName
    else
      try
        liftCoreM <| Lean.realizeGlobalConstNoOverloadCore rawName
      catch _ =>
        throwErrorAt identStx
          s!"atlas commentary for: cannot resolve `{rawName}` in the current environment. \
             Use the fully-qualified name (e.g. `Equiv.Perm`, not `Perm`)."
  let fields := stx[6].getArgs
  -- Top-level metadata is one-and-done: each field may appear at most
  -- once per commentary block, and `page` / `pages` are mutually
  -- exclusive. `figure` is the exception — multiple figure blocks are
  -- allowed and each becomes its own panel.
  let mut pg?      : Option String      := none
  let mut pgEnd?   : Option String      := none
  let mut nm?      : Option String      := none
  let mut aliasNs  : Array Name         := #[]
  let mut aliasRfs : Array (String × String) := #[]
  let mut pref?    : Option String      := none
  let mut nt?      : Option String      := none
  let mut tagStrs  : Array String       := #[]
  let mut isSuppressed : Bool            := false
  let mut alsoNums    : Array (String × String) := #[]
  let mut absentEds   : Array String     := #[]
  let mut pendingFigs : Array Figure := #[]
  let mut sawPage     : Bool := false
  let mut sawPages    : Bool := false
  let mut sawName     : Bool := false
  let mut sawAliases  : Bool := false
  let mut sawPreface  : Bool := false
  let mut sawNotes    : Bool := false
  let mut sawTags     : Bool := false
  let mut sawSuppress : Bool := false
  let mut sawAbsentIn : Bool := false
  for fld in fields do
    match fld with
    | `(atlasCommentaryField| ref $_:ident $_:atlasNumLit)
    | `(atlasCommentaryField| via $_:ident $_:atlasNumLit) =>
      throwErrorAt fld
        "atlas commentary: `ref` / `via` fields are not allowed in v2 — the target is set by `for <ident>` in the command head"
    | `(atlasCommentaryField| page $p:num) =>
      if sawPage then
        throwErrorAt fld "atlas commentary: `page` already set — one-and-done at the block level"
      if sawPages then
        throwErrorAt fld "atlas commentary: `page` conflicts with earlier `pages` — pick one"
      sawPage := true
      pg? := some (toString p.getNat)
    | `(atlasCommentaryField| pages $a:num .. $b:num) =>
      if sawPages then
        throwErrorAt fld "atlas commentary: `pages` already set — one-and-done at the block level"
      if sawPage then
        throwErrorAt fld "atlas commentary: `pages` conflicts with earlier `page` — pick one"
      sawPages := true
      pg? := some (toString a.getNat)
      pgEnd? := some (toString b.getNat)
    | `(atlasCommentaryField| name $s:str) =>
      if sawName then
        throwErrorAt fld "atlas commentary: `name` already set — one-and-done at the block level"
      sawName := true
      nm? := some s.getString
    | `(atlasCommentaryField| aliases [ $entries,* ]) =>
      if sawAliases then
        throwErrorAt fld
          "atlas commentary: `aliases` already set — combine all aliases into one list"
      sawAliases := true
      for entry in entries.getElems do
        match entry with
        | `(aliasEntry| $k:ident $n:atlasNumLit) =>
          let numStr ← atlasNumToStringCmt n
          aliasRfs := aliasRfs.push (k.getId.toString, numStr)
        | `(aliasEntry| $i:ident) =>
          aliasNs := aliasNs.push i.getId
        | _ => throwErrorAt entry "atlas commentary: malformed aliases entry"
    | `(atlasCommentaryField| preface $s:str) =>
      if sawPreface then
        throwErrorAt fld "atlas commentary: `preface` already set — one-and-done at the block level"
      sawPreface := true
      pref? := some s.getString
    | `(atlasCommentaryField| notes $s:str) =>
      if sawNotes then
        throwErrorAt fld "atlas commentary: `notes` already set — one-and-done at the block level"
      sawNotes := true
      nt? := some s.getString
    | `(atlasCommentaryField| tags [ $ts,* ]) =>
      if sawTags then
        throwErrorAt fld
          "atlas commentary: `tags` already set — combine all tags into one list"
      sawTags := true
      for t in ts.getElems do
        tagStrs := tagStrs.push t.getString
    | `(atlasCommentaryField| suppress) =>
      if sawSuppress then
        throwErrorAt fld "atlas commentary: `suppress` already set — one-and-done at the block level"
      sawSuppress := true
      isSuppressed := true
    | `(atlasCommentaryField| also $e:str := $n:str) =>
      alsoNums := alsoNums.push (e.getString, n.getString)
    | `(atlasCommentaryField| absent in [ $es,* ]) =>
      if sawAbsentIn then
        throwErrorAt fld
          "atlas commentary: `absent in` already set — combine all editions into one list"
      sawAbsentIn := true
      for ed in es.getElems do
        absentEds := absentEds.push ed.getString
    | `(atlasCommentaryField| figure := by $fs:atlasFigureField*) =>
      let fig ← elabFigureFields fs.raw (some ("external", resolvedName.toString)) nm?
      pendingFigs := pendingFigs.push fig
    | _ =>
      throwErrorAt fld "atlas commentary: unrecognized field"
  let kind := "external"
  let num := resolvedName.toString
  let block : CommentaryBlock :=
    { targetKind      := kind
      targetNum       := num
      externalTarget? := some resolvedName
      bookPage?       := pg?
      bookEnd?        := pgEnd?
      displayName?    := nm?
      aliasList       := aliasNs
      aliasRefs       := aliasRfs
      bookPreface?    := pref?
      authorNotes?    := nt?
      tagList         := tagStrs
      suppressed      := isSuppressed
      alsoNumbers     := alsoNums
      absentIn        := absentEds }
  modifyEnv (atlasCommentaryExt.addEntry · block)
  for fig in pendingFigs do
    -- Anonymous constructor: `figure` is now a reserved scoped token
    -- (via `acFigure`) so a `{ …, figure := fig }` LHS won't parse.
    let fb : FigureBlock := ⟨kind, num, fig⟩
    modifyEnv (atlasFigureExt.addEntry · fb)
  -- Attach a figure-panel widget bound to the whole commentary block
  -- so the InfoView shows the rendered figures whenever the cursor is
  -- inside `atlas commentary := by …`. Without this the figures only
  -- appear in the InfoView on the theorem's proof side (via
  -- `with_atlas_panels`); commentary blocks otherwise produce no
  -- InfoView content.
  if !pendingFigs.isEmpty then
    if let some figuresHtml := figuresHtmlSection pendingFigs then
      liftCoreM <| Widget.savePanelWidgetInfo
        (hash HtmlDisplayPanel.javascript)
        (return Lean.Json.mkObj [("html", Atlas.htmlToJson figuresHtml)])
        stx
  -- NOTE: in v1 we record alias names in the commentary block but
  -- *don't* generate Lean-level decls for them. Several attempts to
  -- emit `abbrev`/`def`/`notation` either fought the target's
  -- implicit arguments or Lean's antiquotation system; sidestepping
  -- the entire question is fine for the immediate goal (viewer can
  -- display aliases as chips). If you want `Line_separation` to be a
  -- usable identifier inside proofs, add `abbrev Line_separation :=
  -- @«Line separation by an interior point...»` manually for now;
  -- a future pass can automate this once we settle on the right
  -- decl-emission shape.
  pure ()


end Atlas
