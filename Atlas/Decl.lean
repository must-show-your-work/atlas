/-
Atlas/Decl.lean — v2 unified `atlas <kind> <num> := …` decl form (#137).

Phase 2 (#137) scope: body-bearing forms only (theorem/lemma/exercise/
definition/etc.). Axiom form deferred to a follow-up.

Surface syntax:

  atlas exercise 1.2.B.a :=
    name "Show that the invertible elements of Mor(A,A) form a group"
    page 26                            -- or `pages 26..27`
    preface "..."
    tags ["..."]
    aliases [foo, bar 1.2.3]
    notes "..."
    claims (A : C) : T := body
    [/]

The `claims` keyword introduces the decl signature + body in a single
shot. Phase 3 (#140) will extend it to support multi-result blocks.

Per-kind dispatch:
  exercise / lemma / theorem / proposition / corollary / ... → theorem
  definition                                                → def

Metadata flows into `atlasCommentaryExt` keyed by `(targetKind,
targetNum)`. The `[/]` terminator is always optional.

**Implementation note**: this file delegates command-syntax synthesis
to the existing `expandAtlasTheorem` / `expandAtlasDef` helpers in
Atlas/Command.lean. Trying to write equivalent macro-quotes locally
ran into a parser collision between `@[atlas …]` and `Atlas.Commentary`'s
`atlas commentary for …` scoped syntax — reusing the helpers (which
live in a file that doesn't import Atlas.Commentary) sidesteps it
cleanly and DRYs the code besides.
-/

import Lean
import Atlas.Basic
import Atlas.Number
import Atlas.Panels
import Atlas.Command
import Atlas.Commentary

open Lean Elab Command

namespace Atlas

/-! ## Phase 2 syntax declaration -/

-- The `: type` ascription on `claims` is optional. When omitted the
-- type defaults to `True`. The single-result-with-type form
-- `claims : T := body` and the no-type form `claims := body` are both
-- shortcuts that Phase 3's `result`-based block syntax will subsume.
scoped syntax (name := atlasDecl)
  (docComment)? "atlas" rawIdent atlasNumLit ":="
    (ppLine atlasCommentaryField)*
    "claims" (ppSpace bracketedBinder)* (":" term)? ":=" term
    ("[/]")?  : command

/-! ## Metadata-field processing -/

private def isDefKindV2 (kind : String) : Bool := kind == "definition"

private def buildBlockFromFields
    (kind num : String) (fields : Array Syntax) : CommandElabM CommentaryBlock := do
  let mut pg?      : Option String := none
  let mut pgEnd?   : Option String := none
  let mut nm?      : Option String := none
  let mut aliasNs  : Array Name    := #[]
  let mut aliasRfs : Array (String × String) := #[]
  let mut pref?    : Option String := none
  let mut nt?      : Option String := none
  let mut tagStrs  : Array String  := #[]
  let mut suppressed_ : Bool       := false
  for fld in fields do
    match fld with
    | `(atlasCommentaryField| ref $_:ident $_:atlasNumLit)
    | `(atlasCommentaryField| via $_:ident $_:atlasNumLit) =>
      throwErrorAt fld
        "atlas decl: `ref` / `via` fields are not allowed in v2 — \
         the target is the decl being emitted"
    | `(atlasCommentaryField| figure := by $_:atlasFigureField*) =>
      throwErrorAt fld
        "atlas decl: `figure` field not yet supported on v2 decls; \
         use a separate `atlas commentary for` block"
    | `(atlasCommentaryField| page $p:num) =>
      pg? := some (toString p.getNat)
    | `(atlasCommentaryField| pages $a:num .. $b:num) =>
      pg? := some (toString a.getNat)
      pgEnd? := some (toString b.getNat)
    | `(atlasCommentaryField| name $s:str) =>
      nm? := some s.getString
    | `(atlasCommentaryField| aliases [ $entries,* ]) =>
      for entry in entries.getElems do
        match entry with
        | `(aliasEntry| $k:ident $n:atlasNumLit) =>
          let numStr ← match atlasNumToString? n with
            | some s => pure s
            | none   => throwErrorAt n "atlas decl: malformed alias number"
          aliasRfs := aliasRfs.push (k.getId.toString, numStr)
        | `(aliasEntry| $i:ident) =>
          aliasNs := aliasNs.push i.getId
        | _ => throwErrorAt entry "atlas decl: malformed aliases entry"
    | `(atlasCommentaryField| preface $s:str) =>
      pref? := some s.getString
    | `(atlasCommentaryField| notes $s:str) =>
      nt? := some s.getString
    | `(atlasCommentaryField| tags [ $ts,* ]) =>
      for t in ts.getElems do
        tagStrs := tagStrs.push t.getString
    | `(atlasCommentaryField| suppress) =>
      suppressed_ := true
    | _ =>
      throwErrorAt fld "atlas decl: unrecognized metadata field"
  return {
    targetKind      := kind
    targetNum       := num
    externalTarget? := none
    bookPage?       := pg?
    bookEnd?        := pgEnd?
    displayName?    := nm?
    aliasList       := aliasNs
    aliasRefs       := aliasRfs
    bookPreface?    := pref?
    authorNotes?    := nt?
    tagList         := tagStrs
    suppressed      := suppressed_
  }

/-! ## Top-level elaborator -/

@[command_elab atlasDecl]
def elabAtlasDecl : CommandElab := fun stx => do
  -- Layout: [0] doc? [1] "atlas" [2] kindIdent [3] numLit [4] ":="
  --         [5] fields* [6] "claims" [7] binders* [8] (":" term)?
  --         [9] ":=" [10] body [11] terminator?
  let doc? : Option (TSyntax ``Lean.Parser.Command.docComment) :=
    let s := stx[0]
    if s.getNumArgs == 0 then none
    else some ⟨s[0]⟩
  let kind := stx[2].getId.toString
  let numStr ← match atlasNumToString? stx[3] with
    | some s => pure s
    | none   => throwErrorAt stx[3] "atlas decl: malformed number"
  if kind == "axiom" then
    throwError "atlas axiom: axiom form not yet implemented in v2 decl macro \
                (Phase 2 deferred)."
  let fields := stx[5].getArgs
  let binders : TSyntaxArray ``Lean.Parser.Term.bracketedBinder :=
    stx[7].getArgs.map fun s => ⟨s⟩
  -- `(: term)?` is at stx[8]. When present it's a node with two children
  -- (`:` and the term). When absent it's empty — default to True.
  let ty : Term ← do
    let tyGroup := stx[8]
    if tyGroup.getNumArgs == 0 then
      liftMacroM `(True)
    else
      pure ⟨tyGroup[1]⟩
  let body : Term := ⟨stx[10]⟩
  let block ← buildBlockFromFields kind numStr fields
  modifyEnv (atlasCommentaryExt.addEntry · block)
  let titleStr := block.displayName?.getD ""
  let titleStx : TSyntax `str := Syntax.mkStrLit titleStr
  -- Tactic-mode bodies need with_atlas_panels wrap; we do it here
  -- rather than inside the expand helper since expandAtlasDef doesn't
  -- wrap (only expandAtlasTheorem does).
  let bodyWrapped : Term ← if isDefKindV2 kind then pure body
    else liftMacroM <| do
      let kindLit := Syntax.mkStrLit kind
      let numLit  := Syntax.mkStrLit numStr
      match body with
        | `(by $tacs:tacticSeq) =>
            `(by with_atlas_panels $kindLit $numLit $tacs)
        | _ => pure body
  let cmd ← liftMacroM <|
    if isDefKindV2 kind then
      expandAtlasDef kind numStr titleStx binders doc? ty body
    else
      expandAtlasTheorem kind numStr titleStx binders doc? ty bodyWrapped
  elabCommand cmd

end Atlas
