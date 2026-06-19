/-
Atlas/Command.lean — `atlas <kind> <num> "Title" : T := body` command.

The two `syntax` declarations + `macro_rules` that turn an atlas decl
into either a `theorem`, `def`, or `axiom` carrying the `@[atlas k n t]`
attribute. The kind word is parsed via `rawIdent` so it can coexist
with Lean's command keywords (`lemma`, `axiom`, `theorem`) — see the
keyword-collision policy in `docs/keyword_collision.md`.

Body-less arm is reserved for `atlas axiom` (the only kind that doesn't
have a proof).

Depends on `Atlas/Basic.lean` (attribute) and `Atlas/Number.lean`
(atlasNumToString).
-/

import Lean
import Atlas.Basic
import Atlas.Number
import Atlas.Panels

open Lean Elab Command

namespace Atlas

/-! ## Command macros -/

/-- The TSyntax type for a sequence of bracketed binders
    (`{A : T}`, `(x : T)`, `[h : T]`, etc.). Passed through verbatim
    to the underlying `theorem`/`axiom`/`def` declaration. -/
abbrev BracketedBinders := TSyntaxArray ``Lean.Parser.Term.bracketedBinder

/-- An optional doc comment, captured before the `atlas` keyword and
    forwarded onto the generated declaration so `/-- … -/` attaches
    normally. -/
abbrev DocComment? := Option (TSyntax ``Lean.Parser.Command.docComment)

/-- Generate `@[atlas "kind" "num" "title"] theorem «title» <binders> : type := body`,
    prepending an optional doc comment so the macro can be preceded by
    `/-- … -/` like any builtin theorem. -/
def expandAtlasTheorem
    (kind : String) (numStr : String)
    (title : TSyntax `str) (binders : BracketedBinders)
    (doc? : DocComment?) (ty body : Term)
    : MacroM (TSyntax `command) := do
  let kindLit := Syntax.mkStrLit kind
  let numLit  := Syntax.mkStrLit numStr
  -- Preserve the source range of `title` on the generated identifier
  -- so downstream tooling (e.g. SubVerso highlighter) sees a real
  -- definition-site token rather than a synthetic one. `mkIdent` alone
  -- produces a positionless ident, which `SubVerso.Highlighted.definedNames`
  -- treats as not-a-def-site and so omits from the per-decl extraction.
  let ident   := mkIdentFrom title.raw (Name.mkSimple title.getString)
  match doc? with
  | some doc =>
    `($doc:docComment
      @[atlas $kindLit $numLit $title] theorem $ident $binders* : $ty := $body)
  | none =>
    `(@[atlas $kindLit $numLit $title] theorem $ident $binders* : $ty := $body)

def expandAtlasAxiom
    (kind : String) (numStr : String)
    (title : TSyntax `str) (binders : BracketedBinders)
    (doc? : DocComment?) (ty : Term)
    : MacroM (TSyntax `command) := do
  let kindLit := Syntax.mkStrLit kind
  let numLit  := Syntax.mkStrLit numStr
  -- Preserve the source range of `title` on the generated identifier
  -- so downstream tooling (e.g. SubVerso highlighter) sees a real
  -- definition-site token rather than a synthetic one. `mkIdent` alone
  -- produces a positionless ident, which `SubVerso.Highlighted.definedNames`
  -- treats as not-a-def-site and so omits from the per-decl extraction.
  let ident   := mkIdentFrom title.raw (Name.mkSimple title.getString)
  match doc? with
  | some doc =>
    `($doc:docComment
      @[atlas $kindLit $numLit $title] axiom $ident $binders* : $ty)
  | none =>
    `(@[atlas $kindLit $numLit $title] axiom $ident $binders* : $ty)

def expandAtlasDef
    (kind : String) (numStr : String)
    (title : TSyntax `str) (binders : BracketedBinders)
    (doc? : DocComment?) (ty body : Term)
    : MacroM (TSyntax `command) := do
  let kindLit := Syntax.mkStrLit kind
  let numLit  := Syntax.mkStrLit numStr
  -- Preserve the source range of `title` on the generated identifier
  -- so downstream tooling (e.g. SubVerso highlighter) sees a real
  -- definition-site token rather than a synthetic one. `mkIdent` alone
  -- produces a positionless ident, which `SubVerso.Highlighted.definedNames`
  -- treats as not-a-def-site and so omits from the per-decl extraction.
  let ident   := mkIdentFrom title.raw (Name.mkSimple title.getString)
  match doc? with
  | some doc =>
    `($doc:docComment
      @[atlas $kindLit $numLit $title] def $ident $binders* : $ty := $body)
  | none =>
    `(@[atlas $kindLit $numLit $title] def $ident $binders* : $ty := $body)

/-- `@[atlas k n t] abbrev <title> <binders> : T := body` — reducible
    alias (#150). Shape mirrors `expandAtlasDef`; the only difference
    is the emitted Lean decl is `abbrev`, which is shorthand for
    `@[reducible] @[inline] def`. -/
def expandAtlasAbbrev
    (kind : String) (numStr : String)
    (title : TSyntax `str) (binders : BracketedBinders)
    (doc? : DocComment?) (ty body : Term)
    : MacroM (TSyntax `command) := do
  let kindLit := Syntax.mkStrLit kind
  let numLit  := Syntax.mkStrLit numStr
  let ident   := mkIdentFrom title.raw (Name.mkSimple title.getString)
  match doc? with
  | some doc =>
    `($doc:docComment
      @[atlas $kindLit $numLit $title] abbrev $ident $binders* : $ty := $body)
  | none =>
    `(@[atlas $kindLit $numLit $title] abbrev $ident $binders* : $ty := $body)

/-- `@[atlas k n t] instance <title> <binders> : T := body` — named
    instance, term body. For `where`-form bodies see
    `expandAtlasInstanceWhere`. -/
def expandAtlasInstance
    (kind : String) (numStr : String)
    (title : TSyntax `str) (binders : BracketedBinders)
    (doc? : DocComment?) (ty body : Term)
    : MacroM (TSyntax `command) := do
  let kindLit := Syntax.mkStrLit kind
  let numLit  := Syntax.mkStrLit numStr
  let ident   := mkIdentFrom title.raw (Name.mkSimple title.getString)
  match doc? with
  | some doc =>
    `($doc:docComment
      @[atlas $kindLit $numLit $title] instance $ident:ident $binders:bracketedBinder* : $ty := $body)
  | none =>
    `(@[atlas $kindLit $numLit $title] instance $ident:ident $binders:bracketedBinder* : $ty := $body)

-- v1 syntax (the inline `atlas <kind> <num> "Title" (binders)* : T := body`
-- form) was dropped on 2026-06-18 as part of the v2 cutover. All atlas
-- decls now go through `Atlas/Decl.lean`'s unified
-- `atlas <kind> <num> := name "..." claims (binders)* (: T)? := body [/]`
-- form (and its sibling `atlasAxiomDecl` / `atlasWhereDecl` /
-- `atlasInductiveDecl` variants).
--
-- The `expandAtlas{Theorem,Def,Axiom,Instance}` helpers above are
-- shared with the v2 elabs in `Atlas/Decl.lean` — that's why they
-- live here rather than there. Nothing else in this module is
-- user-facing surface anymore.

end Atlas
