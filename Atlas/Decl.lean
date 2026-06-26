/-
Atlas/Decl.lean — v2 unified `atlas <kind> <num> := …` decl form.

**Phase 2 (#137)** — single-result body:

  atlas exercise 1.2.B.a :=
    name "..."
    preface "..."
    tags ["..."]
    claims (A : C) : T := body
    [/]

The optional `: T` defaults to `True` when omitted.

**Phase 3 (#140)** — multi-result inner DSL:

  atlas exercise 1.2.B :=
    name "..."
    claims := by
      result "First sub-claim" : T_a := body_a
      result "Second sub-claim" : T_b := by tac ; tac
      have h : T_h := body_h    -- intermediate; visible to later results
      result 1.2.B.d "Override" : T_d := by ... -- explicit num; advances counter
    [/]

The parent decl (`1.2.B`) becomes the **conjunction** `T_a ∧ T_b ∧ T_d`,
proved by a single tactic block that runs each result's body as a
`have` (so subsequent results see prior results + intermediate haves
in scope) and closes with `exact ⟨...⟩`. Each sub-result also gets a
standalone decl (`1.2.B.a`, `1.2.B.b`, `1.2.B.d`) projected from the
parent. Auto-numbering: a, b, c, ...; explicit overrides advance the
counter past the explicit letter (so after explicit `d`, next auto is
`e`).

Per-kind dispatch:
  exercise / lemma / theorem / proposition / corollary / ... → theorem
  definition                                                → def
-/

import Lean
import Atlas.Basic
import Atlas.Number
import Atlas.Panels
import Atlas.Command
import Atlas.Commentary

open Lean Elab Command

namespace Atlas

/-! ## Phase 3 `result` syntax

Registered as a `tactic` so it parses inside `by <tacticSeq>`, but the
elaborator stub errors at tactic-elab time — the actual processing
happens in `elabAtlasDecl` when it walks the claims block at command
level. -/

scoped syntax (name := atlasResultTac)
  "result" (ppSpace atlasKindLit)? (ppSpace atlasNumLit)? (ppSpace str)?
    (" as " ident)?
    (ppSpace bracketedBinder)* " : " term " := " term : tactic

@[tactic atlasResultTac]
def elabAtlasResultStub : Lean.Elab.Tactic.Tactic := fun _ =>
  throwError "atlas `result`: only valid directly inside an `atlas … claims := by …` block"

/-- `result structure "title" [as <ident>] <binders> [extends …] where
    <fields>` — structure sub-result for `atlas section`. Mirrors the
    standalone `atlas structure 1.1.X := … claims (…) where … [/]`
    shape but emits inline as part of a section. Same `as` clause
    semantics — emits an eta-expanded root alias right after the
    structure decl so subsequent results can refer to the friendly
    handle. `result class` for typeclass variant. -/
scoped syntax (name := atlasResultStructureTac)
  "result" ("structure" <|> "class")
    (ppSpace atlasNumLit)? (ppSpace str)?
    (" as " ident)?
    (ppSpace bracketedBinder)*
    (Lean.Parser.Command.«extends»)?
    " where " Lean.Parser.Command.structFields : tactic

@[tactic atlasResultStructureTac]
def elabAtlasResultStructureStub : Lean.Elab.Tactic.Tactic := fun _ =>
  throwError "atlas `result structure`/`result class`: only valid directly inside an `atlas section … claims := by …` block"

/-- Phase 4 `alternate := by` syntax (#139). Sits inside a `claims :=
    by` block, after a `result`. Reuses the immediately preceding
    `result`'s type and binders, supplies a new proof body. Each
    alternate emits as its own atlas decl with an `alternateOf`
    edge pointing back to the canonical result.

    Number / name are both optional; default auto-numbering is
    `<prev result subNum>.alt<N>` where N is the per-result counter.
    Title defaults to the alternate's subNum (same fallback shape as
    `result`). -/
scoped syntax (name := atlasAlternateTac)
  "alternate" (ppSpace atlasNumLit)? (ppSpace str)? " := " term : tactic

@[tactic atlasAlternateTac]
def elabAtlasAlternateStub : Lean.Elab.Tactic.Tactic := fun _ =>
  throwError "atlas `alternate`: only valid directly inside an `atlas … claims := by …` block, after a `result`"

/-- `variables (binder)*` — block-scoped binders for `atlas section`'s
    sub-results. Each subsequent `result` in the same `claims := by`
    block inherits these binders at emission time (spliced into
    `subAllBinders`). Distinct from Lean's `variable` keyword (singular)
    to avoid command-token collision; the plural reads as "the binders
    that the next several results all reuse". -/
scoped syntax (name := atlasVariablesTac)
  "variables" (ppSpace bracketedBinder)* : tactic

@[tactic atlasVariablesTac]
def elabAtlasVariablesStub : Lean.Elab.Tactic.Tactic := fun _ =>
  throwError "atlas `variables`: only valid directly inside an `atlas section … claims := by …` block, before any `result`"

/-- Per-result `preface "…"` modifier — attaches the book-quote preface
    to the NEXT `result` line. Lets each sub-result carry its own
    paragraph of book prose verbatim, mirroring the structure of an
    `atlas <kind> 1.1.X := … preface "…" …` decl. -/
scoped syntax (name := atlasResultPrefaceTac)
  "preface" str : tactic

@[tactic atlasResultPrefaceTac]
def elabAtlasResultPrefaceStub : Lean.Elab.Tactic.Tactic := fun _ =>
  throwError "atlas `preface`: only valid directly inside an `atlas section … claims := by …` block, before a `result`"

/-- Per-result `notes "…"` modifier — same shape as `preface`, but
    feeds the sub-result's authorial-notes field. -/
scoped syntax (name := atlasResultNotesTac)
  "notes" str : tactic

@[tactic atlasResultNotesTac]
def elabAtlasResultNotesStub : Lean.Elab.Tactic.Tactic := fun _ =>
  throwError "atlas `notes`: only valid directly inside an `atlas section … claims := by …` block, before a `result`"

-- Tell Lean's `linter.unreachableTactic` to NOT recurse into the
-- bodies of our atlas decl commands. Phase 3's `result` tactic is a
-- macro-rewrite artifact: it parses as a tactic (so it can sit inside
-- `claims := by`), but never directly executes — `elabAtlasDecl`
-- rewrites it into a synthetic `have` before elaboration. Adding the
-- outer atlas command kinds to the ignore set is cleaner than trying
-- to attach a matching TacticInfo to each rewritten `result`: it
-- short-circuits the linter's walk at the command boundary, the same
-- way `notation` / `mixfix` / `Term.binderTactic` are already on
-- Lean's built-in ignore list for the same reason.
--
-- Mathlib's `linter.unusedTactic` has its own ignore list — see
-- `Atlas/Compat/Mathlib.lean` for the parallel registration.
builtin_initialize
  _root_.Lean.Linter.Extra.UnreachableTactic.addIgnoreTacticKind `Atlas.atlasDecl
  _root_.Lean.Linter.Extra.UnreachableTactic.addIgnoreTacticKind `Atlas.atlasAxiomDecl
  _root_.Lean.Linter.Extra.UnreachableTactic.addIgnoreTacticKind `Atlas.atlasWhereDecl
  _root_.Lean.Linter.Extra.UnreachableTactic.addIgnoreTacticKind `Atlas.atlasInductiveDecl

/-! ## Phase 2/3 unified decl syntax

The claims-block signature is delegated to Lean's `optDeclSig` /
`declSig` parsers (the same ones used by `def` / `theorem` / `axiom`).
These bundle binders + type as a single syntactic unit and handle
the parser-state interaction with custom notations (`x " ≼ " y =>
parthood x y` and friends) correctly — an inline
`(bracketedBinder)* (":" term)?` shape breaks on whitespace-padded
notations in the type position (#149). -/

scoped syntax (name := atlasDecl)
  (docComment)? (Lean.Parser.Term.attributes)?
  "atlas" rawIdent atlasNumLit ":="
    (ppLine atlasCommentaryField)*
    ("claims" Lean.Parser.Command.optDeclSig ":=" term)?
    ("[/]")?  : command

/-- Body-less variant for `atlas axiom <num> := … claims : T [/]`. The
    metadata block and `[/]` terminator behave the same; the only
    structural difference is no `:= body` arm. Kept as a separate
    syntax (rather than making `:=` optional in `atlasDecl`) so the
    Phase 2/3 elab path stays untouched and the parser never sees the
    "is this Phase 2 with default True body, or axiom?" ambiguity. -/
scoped syntax (name := atlasAxiomDecl)
  (docComment)? (Lean.Parser.Term.attributes)?
  "atlas" rawIdent atlasNumLit ":="
    (ppLine atlasCommentaryField)*
    "claims" Lean.Parser.Command.declSig
    ("[/]")?  : command

/-- `where`-body variant for `class` / `structure` (#145, #146). Body
    is `<optDeclSig> [extends <parents>] where <structFields>` —
    same shape as Lean's class / structure parser. Other kinds are
    rejected.

    Implementation note (#146): splicing `optDeclSig` as a single
    syntax-tree unit (rather than `(bracketedBinder)* (":" term)?`
    inline) is what unblocks `extends`. The previous inline shape
    had the macro-quote parser stuck in "more binders?" mode at the
    position where `extends` should sit.

    NOTE: `instance` doesn't sit here because its `where` form uses
    `structInstFields` (assignment-style) rather than `structFields`
    (declaration-style). The `:= body` form via Phase 2 dispatch
    covers most instances (use a structure literal `{ field := val }`
    for fields-form). -/
scoped syntax (name := atlasWhereDecl)
  (docComment)? (Lean.Parser.Term.attributes)?
  "atlas" rawIdent atlasNumLit ":="
    (ppLine atlasCommentaryField)*
    "claims" Lean.Parser.Command.optDeclSig
      (Lean.Parser.Command.«extends»)?
      " where " Lean.Parser.Command.structFields
    ("[/]")?  : command

/-- Inductive variant (#145). Body is `: T where (| ctor)*`. Kind must
    be `inductive`. -/
scoped syntax (name := atlasInductiveDecl)
  (docComment)? (Lean.Parser.Term.attributes)?
  "atlas" rawIdent atlasNumLit ":="
    (ppLine atlasCommentaryField)*
    "claims" (ppSpace bracketedBinder)*
      (":" term)?
      " where " (Lean.Parser.Command.ctor)*
    ("[/]")?  : command

/-- `atlas alias <kind> <num> => <target>` — wire an atlas-numbered
    decl to a user-friendly Lean ident. Emits `def <target> := <source>`
    where `<source>` is the Lean name atlas registered at `(kind, num)`.

    Use case: sub-results of a Phase 3 decl get atlas-numbered names
    (e.g., `1.1.15.2.b`), but downstream Lean code wants something
    like `Functor.Full`. The alias is just an `inline` def — it preserves
    the canonical decl's identity while giving callers a clean handle. -/
scoped syntax (name := atlasAlias)
  "atlas" "alias" (atlasKindLit)? atlasNumLit " => " ident : command

/-- Search every kind for decls tagged with `number`. Returns
    `(kind, name)` pairs — used when `atlas alias` is invoked without
    an explicit kind word. -/
private def atlasLookupAnyKind (env : Environment) (number : String) :
    List (String × Name) :=
  let state := atlasExt.getState env
  let suffix := "/" ++ number
  state.byKindNumber.toList.foldl (init := []) fun acc (key, names) =>
    if key.endsWith suffix then
      let kind := key.dropRight suffix.length
      acc ++ names.map (fun n => (kind, n))
    else acc

/-- Build an eta-expanded alias decl `<targetName>` whose body delegates
    to `<sourceName>`. Reads the source's type, telescopes its foralls,
    and emits `def target := fun args => source args` — preserves the
    source's calling convention (implicits stay implicit) and avoids
    the typeclass-stuck error you get from `def target := source` when
    source has typeclass implicits Lean can't synth at the def site.

    Shared by `atlas alias` and by inline `result … as <ident>`. -/
private def emitEtaAlias (sourceName targetName : Name) : CommandElabM Unit :=
  liftTermElabM do
    let sourceConst ← getConstInfo sourceName
    let sourceLevels := sourceConst.levelParams.map Level.param
    let sourceType := sourceConst.type
    let value ← Meta.forallTelescope sourceType fun args _body =>
      Meta.mkLambdaFVars args (mkAppN (mkConst sourceName sourceLevels) args)
    let constVal : ConstantVal :=
      ⟨targetName, sourceConst.levelParams, sourceType⟩
    let defnVal : DefinitionVal :=
      ⟨constVal, value, ReducibilityHints.abbrev, DefinitionSafety.safe, [targetName]⟩
    addAndCompile (Declaration.defnDecl defnVal)

@[command_elab atlasAlias]
def elabAtlasAlias : CommandElab := fun stx => do
  -- Layout: [0] "atlas" [1] "alias" [2] (atlasKindLit)? [3] atlasNumLit
  --         [4] "=>" [5] ident
  let kindNode := stx[2]
  let kindOpt : Option String ← if kindNode.getNumArgs == 0 then pure none
                                else match atlasKindToString? kindNode[0] with
                                     | some s => pure (some s)
                                     | none   => throwErrorAt kindNode "atlas alias: malformed kind"
  let numStr ← match atlasNumToString? stx[3] with
    | some s => pure s
    | none   => throwErrorAt stx[3] "atlas alias: malformed number"
  let target : Ident := ⟨stx[5]⟩
  let env ← getEnv
  -- Pick candidates by kind+num if kind given, or by num across all
  -- kinds otherwise. Either way the alias resolves only when there's
  -- exactly one match.
  let candidates : List (String × Name) := match kindOpt with
    | some k => (atlasLookupByNumber env k numStr).map (k, ·)
    | none   => atlasLookupAnyKind env numStr
  match candidates with
  | [] =>
    let kindDesc := kindOpt.getD "<any-kind>"
    throwError s!"atlas alias: no {kindDesc} tagged `{numStr}` found"
  | [(kind, sourceName)] =>
    let targetName := target.getId
    emitEtaAlias sourceName targetName
    let edge : AliasEdge := {
      sourceKind := kind
      sourceNum := numStr
      targetName := targetName
    }
    modifyEnv (atlasAliasExt.addEntry · edge)
  | _ =>
    throwError s!"atlas alias: ambiguous — multiple decls tagged `{numStr}`: {candidates}"

/-! ## Metadata-field processing (shared by Phase 2 and Phase 3) -/

private def isDefKindV2      (kind : String) : Bool := kind == "definition"
private def isInstanceKindV2 (kind : String) : Bool := kind == "instance"
private def isAbbrevKindV2   (kind : String) : Bool := kind == "abbrev"
/-- `atlas section` — book-section grouping with heterogeneous sub-results.
    Parent decl is metadata-only (no Lean artifact emitted for the parent
    itself); each `result` carries its own kind word for per-sub-result
    dispatch. See `docs/atlas_section.md`. -/
private def isSectionKindV2  (kind : String) : Bool := kind == "section"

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
  let mut alsoNums    : Array (String × String) := #[]
  let mut absentEds   : Array String := #[]
  -- Top-level metadata is one-and-done: each field may appear at most
  -- once per decl, and `page` / `pages` are mutually exclusive. (Repeat
  -- markers at the proof-state level are fine — those land inside `by`.)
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
        "atlas decl: `ref` / `via` fields are not allowed in v2 — \
         the target is the decl being emitted"
    | `(atlasCommentaryField| figure := by $_:atlasFigureField*) =>
      throwErrorAt fld
        "atlas decl: `figure` field not yet supported on v2 decls; \
         use a separate `atlas commentary for` block"
    | `(atlasCommentaryField| page $p:num) =>
      if sawPage then
        throwErrorAt fld "atlas decl: `page` already set — one-and-done at the decl level"
      if sawPages then
        throwErrorAt fld "atlas decl: `page` conflicts with earlier `pages` — pick one"
      sawPage := true
      pg? := some (toString p.getNat)
    | `(atlasCommentaryField| pages $a:num .. $b:num) =>
      if sawPages then
        throwErrorAt fld "atlas decl: `pages` already set — one-and-done at the decl level"
      if sawPage then
        throwErrorAt fld "atlas decl: `pages` conflicts with earlier `page` — pick one"
      sawPages := true
      pg? := some (toString a.getNat)
      pgEnd? := some (toString b.getNat)
    | `(atlasCommentaryField| name $s:str) =>
      if sawName then
        throwErrorAt fld "atlas decl: `name` already set — one-and-done at the decl level"
      sawName := true
      nm? := some s.getString
    | `(atlasCommentaryField| aliases [ $entries,* ]) =>
      if sawAliases then
        throwErrorAt fld
          "atlas decl: `aliases` already set — combine all aliases into one list"
      sawAliases := true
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
      if sawPreface then
        throwErrorAt fld "atlas decl: `preface` already set — one-and-done at the decl level"
      sawPreface := true
      pref? := some s.getString
    | `(atlasCommentaryField| notes $s:str) =>
      if sawNotes then
        throwErrorAt fld "atlas decl: `notes` already set — one-and-done at the decl level"
      sawNotes := true
      nt? := some s.getString
    | `(atlasCommentaryField| tags [ $ts,* ]) =>
      if sawTags then
        throwErrorAt fld
          "atlas decl: `tags` already set — combine all tags into one list"
      sawTags := true
      for t in ts.getElems do
        tagStrs := tagStrs.push t.getString
    | `(atlasCommentaryField| suppress) =>
      if sawSuppress then
        throwErrorAt fld "atlas decl: `suppress` already set — one-and-done at the decl level"
      sawSuppress := true
      suppressed_ := true
    | `(atlasCommentaryField| also $e:str := $n:str) =>
      alsoNums := alsoNums.push (e.getString, n.getString)
    | `(atlasCommentaryField| absent in [ $es,* ]) =>
      if sawAbsentIn then
        throwErrorAt fld
          "atlas decl: `absent in` already set — combine all editions into one list"
      sawAbsentIn := true
      for ed in es.getElems do
        absentEds := absentEds.push ed.getString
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
    alsoNumbers     := alsoNums
    absentIn        := absentEds
  }

/-! ## Phase 3 helpers -/

private structure ResultMeta where
  subNum  : String
  letter? : Option Char
  name?   : Option String
  /-- Per-result kind override (`result definition "…" …`). `none` falls
      back to the parent's kind — current Phase 3 behavior. Set when the
      parent is `atlas section` (heterogeneous sub-results) or when the
      user wants a single sub-result to differ from its siblings. -/
  kind?   : Option String
  /-- `result … as <ident> …` — inline alias clause. When set, an alias
      decl named `<ident>` is emitted right after the result's main decl,
      so subsequent sub-results in the same `claims := by` block can
      reference the friendly name (e.g. `Functor.Full` used by a later
      `is full` macro expansion). Same eta-expansion as `atlas alias`. -/
  as?     : Option Ident
  /-- Per-result preface from a preceding `preface "…"` line. Captured
      into the sub-result's `CommentaryBlock`. -/
  preface? : Option String
  /-- Per-result notes from a preceding `notes "…"` line. -/
  notes?   : Option String
  binders : TSyntaxArray ``Lean.Parser.Term.bracketedBinder
  /-- For `result <kind> … : ty := body` (the common form): the type. For
      `result structure/class … where fields`: the type slot is unused;
      `m.structureFields?` carries the body. Defaulted to a dummy when
      the structure path is in effect. -/
  ty      : Term
  body    : Term         -- user's `:= body` literal, pre-with_atlas_panels wrapping
  /-- `result structure/class` where-fields. When set, emission switches
      to structure/class command instead of def/theorem. -/
  structureFields? : Option (TSyntax ``Lean.Parser.Command.structFields)
  /-- `result structure/class` optional `extends` clause. -/
  extends? : Option (TSyntax ``Lean.Parser.Command.«extends»)
  /-- Kind word for structure-path results: `"structure"` or `"class"`.
      `none` for the non-structure path. -/
  whereKind? : Option String
  origStx : Syntax
  deriving Inhabited

/-- Phase 4 (#139) — `alternate := by …` metadata. Each alternate
    sits inside a `claims := by` block, after a `result`. It reuses
    the preceding result's type, supplies a new body, and emits as a
    standalone theorem with an `alternateOf` edge back to the
    canonical result.

    `prevResultSubNum` records the canonical's subNum; `subNum` for
    the alternate itself defaults to `<prev>.alt<N>` (per-result
    counter `N`). `bodyIndex` is the position in `replacedTacs`
    after which the alternate's prefix ends — alternates inline the
    prefix of haves up to (not including) their own position. -/
private structure AlternateMeta where
  subNum            : String
  name?             : Option String
  ty                : Term            -- inherited from prev result
  body              : Term            -- alternate's own body
  prevResultSubNum  : String
  bodyIndex         : Nat              -- where in replacedTacs this alt sits
  origStx           : Syntax
  deriving Inhabited

/-- Try to extract a single trailing lowercase letter from an explicit
    atlas num, assuming it sits one segment below `parent`. Used to
    advance the auto-numbering counter past an explicit `1.2.B.d`. -/
private def parseLetterSuffix? (parent explicit : String) : Option Char :=
  let dotted := parent ++ "."
  if dotted.length + 1 == explicit.length ∧
     (explicit.take dotted.length) == dotted then
    let suffix := explicit.drop dotted.length
    let c := suffix.front
    if 'a' ≤ c ∧ c ≤ 'z' then some c else none
  else none

private def letterFromIndex (n : Nat) : Char :=
  Char.ofNat (n + 'a'.toNat)

/-- A binder produced by `optDeclSig`/`declSig` is a bracketedBinder
    alt — one of the four concrete kinds below. -/
private def isBracketedBinderKind (k : SyntaxNodeKind) : Bool :=
  k == ``Lean.Parser.Term.explicitBinder ∨
  k == ``Lean.Parser.Term.implicitBinder ∨
  k == ``Lean.Parser.Term.strictImplicitBinder ∨
  k == ``Lean.Parser.Term.instBinder

/-- Extract the direct tactic children of a `tacticSeq` node. Handles
    indented and bracketed forms; filters out separator atoms and
    empty `null`-kind nodes (which appear between tactics as
    line-break / separator metadata and would otherwise be mistaken
    for real tactics by callers that count them, breaking shared-prefix
    detection in `elabPhase3`). -/
private def tacticsOfSeq (tacs : Syntax) : Array Syntax := Id.run do
  let inner := tacs[0]
  let listNode :=
    if inner.getKind == ``Lean.Parser.Tactic.tacticSeqBracketed then inner[1]
    else inner[0]
  return listNode.getArgs.filter fun s =>
    !s.isAtom && !(s.getKind == nullKind && s.getNumArgs == 0)

/-- Walk a tacticSeq's direct children, classify each as a `result`,
    an `alternate`, or a pass-through. Returns:
    - `metas` — one per `result`, in source order
    - `alternates` — one per `alternate`, in source order
    - `newTacs` — transformed tactic list (each `result` replaced by a
      `have «subNum» : ty := wrappedBody`; alternates and other
      tactics pass through unchanged though alternates are also
      stripped from the parent's tactic block because they don't
      contribute to the conjunction)
    - `indices` — for each result, its position in `newTacs` -/
private def processClaimsTactics
    (parentNum kind : String) (tacs : Array Syntax)
    : CommandElabM
        (Array ResultMeta × Array AlternateMeta ×
         Array (TSyntax `tactic) × Array Nat ×
         TSyntaxArray ``Lean.Parser.Term.bracketedBinder) := do
  let mut metas      : Array ResultMeta    := #[]
  let mut alternates : Array AlternateMeta := #[]
  let mut newTacs    : Array (TSyntax `tactic) := #[]
  let mut indices    : Array Nat := #[]
  let mut counter    : Nat := 0
  -- per-result alternate counter, keyed by result subNum
  let mut altCounter : Std.HashMap String Nat := {}
  -- `variables (…)*` binders for section-scoped sub-results. Captured
  -- from the first `atlasVariablesTac` in the claims block (if any);
  -- subsequent ones overwrite. Spliced into each sub-result's emission
  -- alongside section variables.
  let mut blockVars : TSyntaxArray ``Lean.Parser.Term.bracketedBinder := #[]
  -- Pending preface / notes from preceding `preface "…"` / `notes "…"`
  -- modifier tacs. Consumed (cleared) by the next `result`.
  let mut pendingPreface : Option String := none
  let mut pendingNotes   : Option String := none
  for tac in tacs do
    if tac.getKind == ``atlasVariablesTac then
      -- Layout: [0] "variables" [1] (bracketedBinder)*
      let vbinders := tac[1].getArgs.filterMap fun s =>
        if isBracketedBinderKind s.getKind then some (⟨s⟩ : TSyntax ``Lean.Parser.Term.bracketedBinder) else none
      blockVars := vbinders
      -- Don't push into newTacs — the `variables` line has no tactic
      -- semantics; it's purely meta-level binder collection.
      continue
    if tac.getKind == ``atlasResultPrefaceTac then
      -- Layout: [0] "preface" [1] str
      match tac[1].isStrLit? with
      | some s => pendingPreface := some s
      | none   => throwErrorAt tac[1] "atlas preface: expected string literal"
      continue
    if tac.getKind == ``atlasResultNotesTac then
      match tac[1].isStrLit? with
      | some s => pendingNotes := some s
      | none   => throwErrorAt tac[1] "atlas notes: expected string literal"
      continue
    if tac.getKind == ``atlasAlternateTac then
      -- Layout: [0] "alternate" [1] (atlasNumLit)? [2] (str)? [3] ":=" [4] body
      if metas.isEmpty then
        throwErrorAt tac
          "atlas `alternate`: must follow a `result` inside the `claims := by` block"
      let prev := metas[metas.size - 1]!
      let numNode  := tac[1]
      let nameNode := tac[2]
      let body : Term := ⟨tac[4]⟩
      let altIdx := (altCounter.get? prev.subNum).getD 0
      let altSubNum ←
        if numNode.getNumArgs == 0 then
          pure s!"{prev.subNum}.alt{altIdx + 1}"
        else
          let raw := numNode[0]
          match atlasNumToString? raw with
          | none => throwErrorAt raw "atlas alternate: malformed sub-number"
          | some s => pure s
      altCounter := altCounter.insert prev.subNum (altIdx + 1)
      let altName? : Option String ←
        if nameNode.getNumArgs == 0 then pure none
        else
          match nameNode[0].isStrLit? with
          | some s => pure (some s)
          | none   => throwErrorAt nameNode "atlas alternate: expected string literal for name"
      alternates := alternates.push {
        subNum            := altSubNum
        name?             := altName?
        ty                := prev.ty
        body              := body
        prevResultSubNum  := prev.subNum
        bodyIndex         := newTacs.size
        origStx           := tac
      }
      -- Fake TacticInfo push, same as for `result` (#147 path-b fix).
      pushInfoLeaf <| .ofTacticInfo {
        elaborator  := decl_name%
        stx         := tac
        mctxBefore  := {}
        goalsBefore := [⟨`Atlas.atlasAlternateFakeMVar⟩]
        mctxAfter   := {}
        goalsAfter  := []
      }
      continue
    if tac.getKind == ``atlasResultStructureTac then
      -- Layout: [0] "result" [1] "structure"|"class"
      --         [2] (atlasNumLit)? [3] (str)? [4] ("as" ident)?
      --         [5] (bracketedBinder)* [6] (extends)? [7] "where"
      --         [8] structFields
      let whereKind := tac[1].getAtomVal
      let numNode'  := tac[2]
      let nameNode' := tac[3]
      let asNode'   := tac[4]
      let binders' : TSyntaxArray ``Lean.Parser.Term.bracketedBinder :=
        tac[5].getArgs.filterMap fun s =>
          if isBracketedBinderKind s.getKind then some ⟨s⟩ else none
      let extOptNode := tac[6]
      let extends'? : Option (TSyntax ``Lean.Parser.Command.«extends») :=
        if extOptNode.getNumArgs == 0 then none else some ⟨extOptNode[0]⟩
      let whereFields : TSyntax ``Lean.Parser.Command.structFields := ⟨tac[8]⟩
      let mkAuto' : Nat → String × Option Char := fun n =>
        let l := letterFromIndex n
        (s!"{parentNum}.{l}", some l)
      let (subNum', letter'?) ←
        if numNode'.getNumArgs == 0 then
          let r := mkAuto' counter
          counter := counter + 1
          pure r
        else
          let raw := numNode'[0]
          match atlasNumToString? raw with
          | none => throwErrorAt raw "atlas result: malformed sub-number"
          | some s =>
            let l? := parseLetterSuffix? parentNum s
            if let some l := l? then
              let idx := l.toNat - 'a'.toNat
              counter := max counter (idx + 1)
            pure (s, l?)
      let name'? : Option String ←
        if nameNode'.getNumArgs == 0 then pure none
        else
          match nameNode'[0].isStrLit? with
          | some s => pure (some s)
          | none   => throwErrorAt nameNode' "atlas result: expected string literal for name"
      let as'? : Option Ident :=
        if asNode'.getNumArgs == 0 then none
        else some ⟨asNode'[1]⟩
      let dummyTy : Term ← `(True)
      let dummyBody : Term ← `(trivial)
      metas := metas.push {
        subNum := subNum', letter? := letter'?, name? := name'?
        kind? := some whereKind
        as? := as'?
        preface? := pendingPreface
        notes?   := pendingNotes
        binders := binders'
        ty := dummyTy, body := dummyBody
        structureFields? := some whereFields
        extends?         := extends'?
        whereKind?       := some whereKind
        origStx := tac
      }
      pendingPreface := none
      pendingNotes := none
      continue
    if tac.getKind != ``atlasResultTac then
      newTacs := newTacs.push ⟨tac⟩
      continue
    -- Layout: [0] "result" [1] (atlasKindLit)? [2] (atlasNumLit)?
    --         [3] (str)? [4] ("as" ident)? [5] (bracketedBinder)*
    --         [6] ":" [7] type [8] ":=" [9] body
    let kindNode := tac[1]
    let numNode  := tac[2]
    let nameNode := tac[3]
    let asNode   := tac[4]
    let binderNode := tac[5]
    let binders : TSyntaxArray ``Lean.Parser.Term.bracketedBinder :=
      binderNode.getArgs.filterMap fun s =>
        if isBracketedBinderKind s.getKind then some ⟨s⟩ else none
    let ty   : Term := ⟨tac[7]⟩
    let body : Term := ⟨tac[9]⟩
    let resultKind? : Option String ←
      if kindNode.getNumArgs == 0 then pure none
      else match atlasKindToString? kindNode[0] with
        | some s => pure (some s)
        | none   => throwErrorAt kindNode "atlas result: malformed kind word"
    -- asNode shape when present: [0] "as" [1] ident. When absent the
    -- option block has 0 args.
    let as? : Option Ident :=
      if asNode.getNumArgs == 0 then none
      else some ⟨asNode[1]⟩
    let mkAuto : Nat → String × Option Char := fun n =>
      let l := letterFromIndex n
      (s!"{parentNum}.{l}", some l)
    let (subNum, letter?) ←
      if numNode.getNumArgs == 0 then
        let r := mkAuto counter
        counter := counter + 1
        pure r
      else
        let raw := numNode[0]
        match atlasNumToString? raw with
        | none => throwErrorAt raw "atlas result: malformed sub-number"
        | some s =>
          let l? := parseLetterSuffix? parentNum s
          if let some l := l? then
            let idx := l.toNat - 'a'.toNat
            counter := max counter (idx + 1)
          pure (s, l?)
    let name? : Option String ←
      if nameNode.getNumArgs == 0 then pure none
      else
        match nameNode[0].isStrLit? with
        | some s => pure (some s)
        | none   => throwErrorAt nameNode "atlas result: expected string literal for name"
    let kindLit := Syntax.mkStrLit kind
    let numLit  := Syntax.mkStrLit subNum
    let wrappedBody : Term ← liftMacroM <| match body with
      | `(by $bodyTacs:tacticSeq) =>
          `(by with_atlas_panels $kindLit $numLit $bodyTacs)
      | _ =>
          `(by with_atlas_panels $kindLit $numLit exact $body)
    let localIdent := mkIdent (Name.mkSimple subNum)
    let haveTac : TSyntax `tactic ←
      `(tactic| have $localIdent:ident : $ty := $wrappedBody)
    indices := indices.push newTacs.size
    newTacs := newTacs.push haveTac
    -- Push a fake `TacticInfo` into the InfoTree pointing at the
    -- original `result` syntax node, with `goalsBefore != goalsAfter`,
    -- so Mathlib's `linter.unusedTactic` eraser finds an entry whose
    -- range matches the result's source range and erases the
    -- "tactic does nothing" warning. Mathlib's
    -- `addIgnoreTacticKind` is module-private in Lean 4.31's module
    -- system, so we can't extend its ignore set the way we did for
    -- Lean-core and Batteries (see `Atlas/Compat/Mathlib.lean`).
    -- This is #147's path-(b) fix.
    pushInfoLeaf <| .ofTacticInfo {
      elaborator  := decl_name%
      stx         := tac
      mctxBefore  := {}
      goalsBefore := [⟨`Atlas.atlasResultFakeMVar⟩]
      mctxAfter   := {}
      goalsAfter  := []
    }
    metas := metas.push {
      subNum := subNum, letter? := letter?, name? := name?
      kind? := resultKind?
      as? := as?
      preface? := pendingPreface
      notes?   := pendingNotes
      binders := binders, ty := ty, body := body
      structureFields? := none
      extends?         := none
      whereKind?       := none
      origStx := tac
    }
    -- Consume pending modifiers — they apply to this result only.
    pendingPreface := none
    pendingNotes := none
  return (metas, alternates, newTacs, indices, blockVars)

/-- ∀-close `ty` over `binders`. Empty binders → `ty` unchanged. -/
private def closeOverBinders
    (binders : TSyntaxArray ``Lean.Parser.Term.bracketedBinder)
    (ty : Term) : MacroM Term := do
  if binders.isEmpty then pure ty
  else `(∀ $binders:bracketedBinder*, $ty)

/-- Right-associated parent type aggregating sub-result types.
    For Prop-valued kinds (theorem / lemma / exercise / ...): conjunction
    `T_1 ∧ T_2 ∧ ... ∧ T_n` (or `True` for empty).
    For Type-valued kinds (definition / abbrev): product `T_1 × T_2 × ...`
    (or `Unit` for empty). Each `T_i` is ∀-closed over its per-result
    binders so that result references in the parent's body resolve to
    fully-quantified sub-result decls. -/
private def buildParentType
    (kind : String) (metas : Array ResultMeta) : MacroM Term := do
  let isType := isDefKindV2 kind ∨ isAbbrevKindV2 kind
  if metas.isEmpty then
    if isType then `(PUnit) else `(True)
  else
    let n := metas.size
    let mut acc : Term ← closeOverBinders metas[n - 1]!.binders metas[n - 1]!.ty
    for i in [1:n] do
      let j := n - 1 - i
      let ty ← closeOverBinders metas[j]!.binders metas[j]!.ty
      if isType then
        -- `PProd` (vs `Prod`) so the parent type accepts Prop-valued
        -- sub-results too — `atlas definition` of Prop predicates
        -- (e.g. `Functor.Full`) has sub-result types in `Prop`, which
        -- `Prod : Type → Type → Type` rejects. `PProd : Sort u → Sort v →
        -- Sort (max u v)` is universe-polymorphic; `.1`/`.2` projections
        -- still work uniformly.
        acc ← `(PProd $ty $acc)
      else
        acc ← `($ty ∧ $acc)
    return acc

/-- Build a `tacticSeq` from an array of tactic syntaxes. -/
private def mkTacticSeq (tacs : Array (TSyntax `tactic))
    : MacroM (TSyntax ``Lean.Parser.Tactic.tacticSeq) :=
  `(tacticSeq| $[$tacs]*)

-- (moved to before processClaimsTactics; this section now empty)

/-- True iff `stx` syntactically mentions an identifier matching `target`
    (single-component name match). Used by `elabPhase3` to decide which
    section binders' idents actually need to be applied at the parent's
    use site — Lean's `variable` mechanism auto-includes only those
    section vars that the parent's body / signature references, so
    blindly applying every section binder ident produces "function
    expected" errors on unused ones. -/
private partial def syntaxMentions (stx : Syntax) (target : Lean.Name) : Bool :=
  if stx.isIdent then stx.getId == target
  else stx.getArgs.any (syntaxMentions · target)

/-- Apply user-supplied `@[attr, …]` prefix to the main proof artifact
    via a post-hoc `attribute […] <ident>` command. Attached to the
    MAIN decl only (Phase 2 single decl, or Phase 3 parent conjunction);
    Phase 3 sub-results, atlas-number aliases, and alternates are
    projections from the parent and don't get the user attrs.

    Post-hoc rather than splicing into the same `@[…]` block as the
    `@[atlas …]` marker: Lean's declModifiers allows only ONE
    `attributes` block per decl, so merging would require SepArray
    surgery. The post-hoc form is semantically equivalent — attributes
    take effect when the command runs. -/
private def applyUserAttrs
    (attrs? : Option Syntax) (declName : Name) : CommandElabM Unit := do
  let some attrs := attrs? | return
  -- `Lean.Parser.Term.attributes` node layout:
  --   [0] "@["  [1] sepArray of `attrInstance`  [2] "]"
  let attrInsts : Array (TSyntax ``Lean.Parser.Term.attrInstance) :=
    attrs[1].getSepArgs.map fun s => ⟨s⟩
  if attrInsts.isEmpty then return
  let ident := mkIdent declName
  let cmd ← liftMacroM <| `(attribute [$attrInsts,*] $ident)
  elabCommand cmd

/-! ## Phase 3 elaboration -/

private def elabPhase3
    (kind numStr : String)
    (doc? : Option (TSyntax ``Lean.Parser.Command.docComment))
    (attrs? : Option Syntax)
    (fields : Array Syntax)
    (binders : TSyntaxArray ``Lean.Parser.Term.bracketedBinder)
    (tacs : TSyntax ``Lean.Parser.Tactic.tacticSeq)
    : CommandElabM Unit := do
  if !binders.isEmpty then
    throwError "atlas decl Phase 3 (#140): explicit binders on `claims (…) := by` \
                not yet supported with `result`-block syntax; use section variables instead"
  let block ← buildBlockFromFields kind numStr fields
  let directTacs := tacticsOfSeq tacs.raw
  -- `indices` was needed when sub-results inlined the prefix tactics
  -- up to their position; with projection-from-parent that's gone,
  -- but alternates still inline so we keep them for that loop.
  let (metas, alternates, replacedTacs, _indices, blockVars) ←
    processClaimsTactics numStr kind directTacs
  if metas.isEmpty then
    throwError "atlas decl Phase 3: `claims := by` block contains no `result` items"
  let isSection : Bool := isSectionKindV2 kind
  -- For `atlas section`, sub-results are heterogeneous and the parent
  -- carries no Lean-level content. `buildParentType` would synthesize a
  -- meaningless conjunction over mixed-kind sub-result types (and
  -- typically fail to typecheck — Prop ∧ Type doesn't unify). Use `True`
  -- as a placeholder; it never gets emitted (see below).
  let conjType ←
    if isSection then liftMacroM <| `(True)
    else liftMacroM <| buildParentType kind metas
  -- Dispatch: does the claims block have a "shared prefix" — non-result
  -- tactics interleaved with `result`s? If so, sub-results MUST project
  -- from the parent's elaboration to inherit local bindings (intros,
  -- haves) that the prefix introduced. If NOT (all tactics in
  -- replacedTacs are synthesized haves, one per result), each sub-result
  -- can be emitted independently with its own body — which avoids
  -- universe-metavar leaks when sub-results have unrelated
  -- universe-polymorphic types (projection from a single parent forces
  -- all conjuncts to share a universe assignment, leaking unconstrained
  -- vars at projection sites).
  -- Section forces independent path: heterogeneous sub-results can't
  -- share a parent projection (different kinds emit different decls).
  let hasSharedPrefix : Bool := ¬isSection ∧ replacedTacs.size > metas.size
  -- Register parent in env extension.
  modifyEnv (atlasCommentaryExt.addEntry · block)
  let parentTitleStr := block.displayName?.getD numStr
  let parentTitleStx : TSyntax `str := Syntax.mkStrLit parentTitleStr
  let fileMap ← getFileMap
  let n := metas.size
  let sectionBinders : TSyntaxArray ``Lean.Parser.Term.bracketedBinder :=
    (← getScope).varDecls.map (⟨·.raw.unsetTrailing⟩)
  -- If `sectionBinders` has at least one explicit `(x : T)` binder, the
  -- current emission path applies those explicit idents to each sub-result
  -- reference in the parent's body — that gives Lean enough info to fill
  -- the implicit/instance section args via unification. If sectionBinders
  -- is *all* implicit/instance (e.g., `{A B : Type} [Category A]
  -- [Category B]`), there's nothing explicit to apply, the parent body
  -- becomes a bare `⟨sub_a, sub_b⟩`, and Lean gets stuck on
  -- `Category ?m` for the unfilled section implicits. In that case we
  -- drop sectionBinders from both sub-result and parent emission and
  -- rely on Lean's `variable` auto-include — sub-result's type / body
  -- reference the section vars, so auto-include pulls them in.
  let hasExplicitSectionVars : Bool :=
    sectionBinders.any (·.raw.getKind == ``Lean.Parser.Term.explicitBinder)
  let kindLit := Syntax.mkStrLit kind
  -- Build parent body based on strategy.
  let parentBody : Term ← liftMacroM <| do
    if hasSharedPrefix then
      -- Shared-prefix path: parent runs the full tactic block, results
      -- become local haves, exact tuples them up. Sub-results below
      -- project from this parent.
      let conjIdents : TSyntaxArray `term := metas.map fun m =>
        ⟨mkIdent (Name.mkSimple m.subNum)⟩
      let parentExact : TSyntax `tactic ←
        if n == 1 then
          `(tactic| exact $(conjIdents[0]!))
        else
          `(tactic| exact ⟨$conjIdents,*⟩)
      let parentTacs := replacedTacs.push parentExact
      let seq ← mkTacticSeq parentTacs
      `(by $seq:tacticSeq)
    else
      -- Independent path: sub-results are emitted with `sectionBinders`
      -- explicit (so the user-supplied body's references to section
      -- vars resolve — macro-spliced idents don't inherit the user's
      -- variable scope, so we need the binders in the emitted decl).
      -- Parent applies ALL explicit section binders to each sub-result
      -- ref; implicits/instances fill via unification against the
      -- parent's own auto-included binders.
      let subRefs : TSyntaxArray `term ← metas.mapM fun m => do
        let titleIdent : Term :=
          ⟨mkIdent (Name.mkSimple (m.name?.getD m.subNum))⟩
        let mut acc : Term := titleIdent
        for b in sectionBinders do
          if b.raw.getKind == ``Lean.Parser.Term.explicitBinder then
            for arg in b.raw[1].getArgs do
              if arg.isIdent then
                acc ← `($acc $(⟨arg⟩))
        pure acc
      -- Singleton: parent body is just the sub-ref (parent type = T_1,
      -- no Prod/And wrap). Multi: anonymous constructor over the refs.
      if n == 1 then
        pure subRefs[0]!
      else
        `(⟨$subRefs,*⟩)
  if !hasSharedPrefix then
    -- Two-pass emission for incremental command reuse (see `Note
    -- [Incremental Macros]` in Lean.Elab.Command). Pass 1 builds all
    -- sub-result command syntax (pure, no env effects). Pass 2 sets
    -- up a `MacroExpandedSnapshot` so each sub-result's `elabCommand`
    -- call gets its own snap promise — Lean's def/theorem elab uses
    -- the snap for tactic-snapshot reuse, so edits to atlas-section
    -- metadata (preface / notes / etc.) re-run the outer command but
    -- skip proof re-elaboration on each unchanged sub-result.
    let mut subCmds : Array Syntax := #[]
    let mut perMeta :
        Array (CommentaryBlock × TSyntaxArray ``Lean.Parser.Term.bracketedBinder ×
               String × TSyntax `str × String × Term × Option (Option Nat × Option Nat)) := #[]
    for m in metas do
      let (resStart?, resEnd?) := match m.origStx.getRange? with
        | some r => (some (fileMap.toPosition r.start).line,
                     some (fileMap.toPosition r.stop).line)
        | none => (none, none)
      let subBlock : CommentaryBlock := {
        targetKind := kind, targetNum := m.subNum
        externalTarget? := none, bookPage? := none, bookEnd? := none
        displayName? := m.name?, aliasList := #[], aliasRefs := #[]
        bookPreface? := m.preface?, authorNotes? := m.notes?, tagList := #[]
        suppressed := false
        resultLineStart? := resStart?
        resultLineEnd?   := resEnd?
      }
      let numLit := Syntax.mkStrLit m.subNum
      let wrappedBody : Term ← liftMacroM <| match m.body with
        | `(by $bodyTacs:tacticSeq) =>
            `(by with_atlas_panels $kindLit $numLit $bodyTacs)
        | _ =>
            `(by with_atlas_panels $kindLit $numLit exact $(m.body))
      let subTitleStr := m.name?.getD m.subNum
      let subTitleStx : TSyntax `str := Syntax.mkStrLit subTitleStr
      let subAllBinders :=
        let base := if hasExplicitSectionVars then sectionBinders ++ m.binders
                    else m.binders
        blockVars ++ base
      let subKind := m.kind?.getD kind
      let subCmd ← liftMacroM <|
        if let some fields := m.structureFields? then
          let subIdent : Ident :=
            mkIdentFrom subTitleStx.raw (Name.mkSimple subTitleStr)
          let subKindLit := Syntax.mkStrLit subKind
          let subNumLit  := Syntax.mkStrLit m.subNum
          match m.extends?, subKind with
          | some ext, "class" =>
            `(@[atlas $subKindLit $subNumLit $subTitleStx]
              class $subIdent:ident $subAllBinders* $ext:extends where $fields:structFields)
          | some ext, _ =>
            `(@[atlas $subKindLit $subNumLit $subTitleStx]
              structure $subIdent:ident $subAllBinders* $ext:extends where $fields:structFields)
          | none, "class" =>
            `(@[atlas $subKindLit $subNumLit $subTitleStx]
              class $subIdent:ident $subAllBinders* where $fields:structFields)
          | none, _ =>
            `(@[atlas $subKindLit $subNumLit $subTitleStx]
              structure $subIdent:ident $subAllBinders* where $fields:structFields)
        else if isDefKindV2 subKind then
          expandAtlasDef subKind m.subNum subTitleStx subAllBinders none m.ty wrappedBody
        else if isAbbrevKindV2 subKind then
          expandAtlasAbbrev subKind m.subNum subTitleStx subAllBinders none m.ty wrappedBody
        else
          expandAtlasTheorem subKind m.subNum subTitleStx subAllBinders none m.ty wrappedBody
      subCmds := subCmds.push subCmd
      perMeta := perMeta.push (subBlock, subAllBinders, subKind, subTitleStx, subTitleStr, m.ty, none)
    -- Snap setup: resolve the section's MacroExpandedSnapshot with one
    -- promise per sub-command. Old snapshots (from prior elaborations)
    -- get matched per-position for reuse.
    let snap? := (← read).snap?
    let stxNewExpansion : Syntax := mkNullNode subCmds
    let mut cmdPromises : Array (IO.Promise Lean.Language.DynamicSnapshot) := #[]
    let mut oldSnapForReuse? : Option Lean.Elab.Command.MacroExpandedSnapshot := none
    let mut oldCmds? : Option (Array Syntax) := none
    let macroDeclName : Name := `Atlas.atlasSection
    if let some snap := snap? then
      let nextMacroScope := (← get).nextMacroScope
      let hasTraces := (← getTraceState).traces.size > 0
      oldSnapForReuse? := do
        let oldSnap ← snap.old?
        let oldSnap ← oldSnap.val.get.toTyped? Lean.Elab.Command.MacroExpandedSnapshot
        guard <| oldSnap.macroDecl == macroDeclName
        guard <| oldSnap.newNextMacroScope == nextMacroScope
        guard <| !oldSnap.hasTraces && !hasTraces
        return oldSnap
      if snap.old?.isSome && oldSnapForReuse?.isNone then
        snap.old?.forM (·.val.cancelRec)
      oldCmds? := oldSnapForReuse?.map fun old =>
        if old.newStx.isOfKind nullKind then old.newStx.getArgs else #[old.newStx]
      let promises ← subCmds.mapM fun _ => IO.Promise.new
      cmdPromises := promises
      let cancelTk? := (← read).cancelTk?
      snap.new.resolve <| .ofTyped {
        diagnostics := .empty
        macroDecl := macroDeclName
        newStx := stxNewExpansion
        newNextMacroScope := nextMacroScope
        hasTraces
        next := Array.zipWith (fun cmdPromise cmd =>
          { stx? := some cmd, task := cmdPromise.resultD default, cancelTk? })
          promises subCmds
        : Lean.Elab.Command.MacroExpandedSnapshot
      }
    -- Pass 2: emit each sub-result with snap reader (if available) so
    -- proof bodies snapshot individually. Title alias + as alias stay
    -- inline — they're cheap and don't have proof elab.
    let mut reusedCmds : Bool := true
    let opts ← getOptions
    let mut i : Nat := 0
    for m in metas do
      let (subBlock, subAllBinders, subKind, _subTitleStx, subTitleStr, mTy, _) := perMeta[i]!
      modifyEnv (atlasCommentaryExt.addEntry · subBlock)
      let subCmd := subCmds[i]!
      let oldCmd? : Option Syntax := oldCmds?.bind (·[i]?)
      match cmdPromises[i]? with
      | some cmdPromise =>
        let oldSnapTask : Option (Lean.Language.SyntaxGuarded (Lean.Language.SnapshotTask Lean.Language.DynamicSnapshot)) := do
          guard reusedCmds
          let old ← oldSnapForReuse?
          return { stx := (← oldCmd?), val := (← old.next[i]?) }
        withReader ({ · with snap? := some {
          new := cmdPromise
          old? := oldSnapTask
        } }) do
          if oldSnapForReuse?.isSome && (← read).snap?.isNone then
            oldSnapForReuse?.bind (·.next[i]?) |>.forM (·.cancelRec)
          elabCommand subCmd
          cmdPromise.resolve default
        reusedCmds := reusedCmds && oldCmd?.any (·.eqWithInfoAndTraceReuse opts subCmd)
      | none =>
        elabCommand subCmd
      -- Guard alias paths on the source decl actually landing in env.
      -- Skipped when the result body's type errored out — keeps the
      -- diagnostic focused on the real failure instead of cascading
      -- into "Unknown identifier `«long title»`".
      let sourceQualifiedName := (← getCurrNamespace) ++ Name.mkSimple subTitleStr
      let sourceLanded := (← getEnv).contains sourceQualifiedName
      -- Inline `as <ident>` alias.
      if sourceLanded then
        if let some asIdent := m.as? then
          let sourceName := sourceQualifiedName
          let targetName := asIdent.getId
          unless (← getEnv).contains targetName do
            emitEtaAlias sourceName targetName
            let edge : AliasEdge := {
              sourceKind := subKind
              sourceNum  := m.subNum
              targetName := targetName
            }
            modifyEnv (atlasAliasExt.addEntry · edge)
      -- Atlas-number alias (e.g., «1.1.B.a»). Skipped when the title
      -- IS the atlas number, and for structure/class results.
      if sourceLanded ∧ subTitleStr != m.subNum ∧ m.structureFields?.isNone then
        let titleIdent : Term := ⟨mkIdent (Name.mkSimple subTitleStr)⟩
        let mut titleApplied : Term := titleIdent
        for b in sectionBinders do
          if b.raw.getKind == ``Lean.Parser.Term.explicitBinder then
            for arg in b.raw[1].getArgs do
              if arg.isIdent then
                titleApplied ← `($titleApplied $(⟨arg⟩))
        for b in blockVars do
          if b.raw.getKind == ``Lean.Parser.Term.explicitBinder then
            for arg in b.raw[1].getArgs do
              if arg.isIdent then
                titleApplied ← `($titleApplied $(⟨arg⟩))
        for b in m.binders do
          if b.raw.getKind == ``Lean.Parser.Term.explicitBinder then
            for arg in b.raw[1].getArgs do
              if arg.isIdent then
                titleApplied ← `($titleApplied $(⟨arg⟩))
        let aliasIdent := mkIdent (Name.mkSimple m.subNum)
        let aliasName := (← getCurrNamespace) ++ aliasIdent.getId
        unless (← getEnv).contains aliasName do
          let aliasCmd ←
            if isDefKindV2 subKind ∨ isAbbrevKindV2 subKind then
              `(def $aliasIdent $subAllBinders* : $mTy := $titleApplied)
            else
              `(theorem $aliasIdent $subAllBinders* : $mTy := $titleApplied)
          elabCommand aliasCmd
      i := i + 1
  -- Parent: shared-prefix path uses `#[]` (parent's body is a tactic
  -- block from the user's source with intact hygiene, so Lean's
  -- `variable` auto-includes correctly). Independent path uses
  -- `sectionBinders` when there's at least one explicit section var
  -- (parent's body is term-mode with macro-spliced references that
  -- don't inherit user variable scope, so we need the binders in the
  -- emitted decl). All-implicit section drops to `#[]` — same reason
  -- as sub-results above: rely on auto-include.
  let parentBinders :=
    if hasSharedPrefix ∨ ¬hasExplicitSectionVars then #[] else sectionBinders
  -- Skip parent decl emission for `atlas section`: the parent is
  -- metadata-only, registered in `atlasCommentaryExt` (above) but no
  -- Lean decl. Downstream tools that want a parent identifier fall back
  -- to the env-extension lookup. (See `docs/atlas_section.md` #1.)
  unless isSection do
    let parentCmd ← liftMacroM <|
      if isDefKindV2 kind then
        expandAtlasDef kind numStr parentTitleStx parentBinders doc? conjType parentBody
      else if isAbbrevKindV2 kind then
        expandAtlasAbbrev kind numStr parentTitleStx parentBinders doc? conjType parentBody
      else
        expandAtlasTheorem kind numStr parentTitleStx parentBinders doc? conjType parentBody
    elabCommand parentCmd
    -- User-supplied `@[…]` prefix attaches to the parent only — not to
    -- sub-results / aliases / alternates. See `applyUserAttrs` doc.
    applyUserAttrs attrs? (Name.mkSimple parentTitleStr)
  -- Emit each sub-result as a standalone theorem whose body PROJECTS
  -- from the parent's conjunction proof — `parent.1`, `parent.2.1`,
  -- etc. — rather than re-elaborating the prefix tactics.
  --
  -- Why: the older shape (re-run prefix + `exact <localName>`) caused
  -- the user's claims-block body to be elaborated once per sub-result
  -- AND once per alternate that includes that result in its prefix.
  -- For N results, every tactic position inside a result body showed
  -- N identical goal sets in the LSP InfoView. Projection-from-parent
  -- means the prefix is elaborated exactly once (by the parent), so
  -- the InfoView shows exactly one goal set at any cursor position.
  --
  -- Semantically equivalent: parent's `exact ⟨h₁, …, hₙ⟩` produces a
  -- right-associated And-tuple; the i-th component is recoverable via
  -- `.1` / `.2.1` / … / `.2.…2` projection. Same value, same simp
  -- behavior, same definitional unfolding.
  --
  -- Section vars: sub-results take the same `sectionBinders` as
  -- alternates do, so the parent reference inside the sub-result
  -- body can apply EXPLICIT section vars (implicits / instances are
  -- inferred by Lean's auto-fill). Without explicit binders, parent's
  -- explicit args wouldn't be in scope to apply, and `parent.proj`
  -- would fail because parent is a `∀ A, …` function not a value.
  -- Projection-from-parent emission path. Only runs when there's a
  -- shared prefix (non-result tactics interleaved with results); the
  -- independent-emission path above already handled the no-prefix case
  -- including aliases and CommentaryBlock registration for each
  -- sub-result.
  if hasSharedPrefix then
    let parentIdent : Term :=
      ⟨mkIdent (Name.mkSimple parentTitleStr)⟩
    -- Apply each EXPLICIT section binder whose ident appears in
    -- `conjType` (the parent's type) — Lean's `variable` mechanism
    -- auto-includes only used section vars, so applying an unused
    -- one would produce "function expected".
    let parentApplied : Term ← do
      let mut acc : Term := parentIdent
      for b in sectionBinders do
        if b.raw.getKind == ``Lean.Parser.Term.explicitBinder then
          for arg in b.raw[1].getArgs do
            if arg.isIdent ∧ syntaxMentions conjType.raw arg.getId then
              acc ← `($acc $(⟨arg⟩))
      pure acc
    for i in [:n] do
      let m := metas[i]!
      let (resStart?, resEnd?) := match m.origStx.getRange? with
        | some r => (some (fileMap.toPosition r.start).line,
                     some (fileMap.toPosition r.stop).line)
        | none => (none, none)
      let subBlock : CommentaryBlock := {
        targetKind := kind, targetNum := m.subNum
        externalTarget? := none, bookPage? := none, bookEnd? := none
        displayName? := m.name?, aliasList := #[], aliasRefs := #[]
        bookPreface? := none, authorNotes? := none, tagList := #[]
        suppressed := false
        resultLineStart? := resStart?
        resultLineEnd?   := resEnd?
      }
      modifyEnv (atlasCommentaryExt.addEntry · subBlock)
      -- Projection term: walk down the right-associated And-tuple to
      -- the i-th conjunct.
      let mut projTerm : Term := parentApplied
      if n > 1 then
        let dot2s := if i == n - 1 then n - 1 else i
        for _ in [:dot2s] do
          projTerm ← `($projTerm.2)
        if i < n - 1 then
          projTerm ← `($projTerm.1)
      -- Tactic-mode body with `show` re-stating the expected type
      -- anchors universe inference against the sub-result's type.
      let subBody : Term ← `(by show $(m.ty); exact $projTerm)
      let subTitleStr := m.name?.getD m.subNum
      let subTitleStx : TSyntax `str := Syntax.mkStrLit subTitleStr
      let subCmd ← liftMacroM <|
        if isDefKindV2 kind then
          expandAtlasDef kind m.subNum subTitleStx sectionBinders none m.ty subBody
        else if isAbbrevKindV2 kind then
          expandAtlasAbbrev kind m.subNum subTitleStx sectionBinders none m.ty subBody
        else
          expandAtlasTheorem kind m.subNum subTitleStx sectionBinders none m.ty subBody
      elabCommand subCmd
      if subTitleStr != m.subNum then
        let titleIdent : Term := ⟨mkIdent (Name.mkSimple subTitleStr)⟩
        let mut titleApplied : Term := titleIdent
        for b in sectionBinders do
          if b.raw.getKind == ``Lean.Parser.Term.explicitBinder then
            for arg in b.raw[1].getArgs do
              if arg.isIdent then
                titleApplied ← `($titleApplied $(⟨arg⟩))
        let aliasIdent := mkIdent (Name.mkSimple m.subNum)
        let aliasCmd ←
          if isDefKindV2 kind ∨ isAbbrevKindV2 kind then
            `(def $aliasIdent $sectionBinders* : $(m.ty) := $titleApplied)
          else
            `(theorem $aliasIdent $sectionBinders* : $(m.ty) := $titleApplied)
        elabCommand aliasCmd
  -- Phase 4 (#139) — emit each `alternate` as a standalone theorem.
  -- Same inline-prefix pattern as sub-results so the alternate sees the
  -- shared haves and prior results in scope. Type is inherited from
  -- the preceding result; only the body differs. Registered with
  -- `alternateOf? := some (kind, prevResultSubNum)` so the dumper can
  -- emit an `alternate_of` edge.
  for alt in alternates do
    -- Same range-capture as for results.
    let (altStart?, altEnd?) := match alt.origStx.getRange? with
      | some r => (some (fileMap.toPosition r.start).line,
                   some (fileMap.toPosition r.stop).line)
      | none => (none, none)
    let altBlock : CommentaryBlock := {
      targetKind := kind, targetNum := alt.subNum
      externalTarget? := none, bookPage? := none, bookEnd? := none
      displayName? := alt.name?, aliasList := #[], aliasRefs := #[]
      alternateOf? := some (kind, alt.prevResultSubNum)
      bookPreface? := none, authorNotes? := none, tagList := #[]
      suppressed := false
      resultLineStart? := altStart?
      resultLineEnd?   := altEnd?
    }
    modifyEnv (atlasCommentaryExt.addEntry · altBlock)
    let prefixTacs := replacedTacs.extract 0 alt.bodyIndex
    let kindLit := Syntax.mkStrLit kind
    let numLit  := Syntax.mkStrLit alt.subNum
    let wrappedAltBody : Term ← liftMacroM <| match alt.body with
      | `(by $bodyTacs:tacticSeq) =>
          `(by with_atlas_panels $kindLit $numLit $bodyTacs)
      | _ =>
          `(by with_atlas_panels $kindLit $numLit exact $(alt.body))
    let altLocalIdent := mkIdent (Name.mkSimple alt.subNum)
    let altHave : TSyntax `tactic ←
      `(tactic| have $altLocalIdent:ident : $(alt.ty) := $wrappedAltBody)
    let altExact : TSyntax `tactic ← `(tactic| exact $altLocalIdent:ident)
    let altTacs := prefixTacs.push altHave |>.push altExact
    let altBody : Term ← liftMacroM <| do
      let seq ← mkTacticSeq altTacs
      `(by $seq:tacticSeq)
    let altTitleStr := alt.name?.getD alt.subNum
    let altTitleStx : TSyntax `str := Syntax.mkStrLit altTitleStr
    let altCmd ← liftMacroM <|
      expandAtlasTheorem kind alt.subNum altTitleStx sectionBinders none alt.ty altBody
    elabCommand altCmd
    -- Mirror sub-results: emit a plain Lean alias under the atlas-
    -- number form so `#print «5.3.a.alt1»` etc. work alongside the
    -- title-named decl. Skipped when the alt has no name (title ==
    -- subNum) — the title-named decl IS the atlas-number form.
    if altTitleStr != alt.subNum then
      let altTitleIdent : Term := ⟨mkIdent (Name.mkSimple altTitleStr)⟩
      let mut altTitleApplied : Term := altTitleIdent
      -- Apply all explicit section binders (see sub-result alias above).
      for b in sectionBinders do
        if b.raw.getKind == ``Lean.Parser.Term.explicitBinder then
          for arg in b.raw[1].getArgs do
            if arg.isIdent then
              altTitleApplied ← `($altTitleApplied $(⟨arg⟩))
      let altAliasIdent := mkIdent (Name.mkSimple alt.subNum)
      let altAliasCmd ←
        `(theorem $altAliasIdent $sectionBinders* : $(alt.ty) := $altTitleApplied)
      elabCommand altAliasCmd

/-! ## Phase 2 elaboration (single result) -/

private def elabPhase2
    (kind numStr : String)
    (doc? : Option (TSyntax ``Lean.Parser.Command.docComment))
    (attrs? : Option Syntax)
    (fields : Array Syntax)
    (binders : TSyntaxArray ``Lean.Parser.Term.bracketedBinder)
    (tyGroup : Syntax) (body : Term)
    : CommandElabM Unit := do
  let ty : Term ←
    if tyGroup.getNumArgs == 0 then liftMacroM `(True)
    else pure ⟨tyGroup[1]⟩
  let block ← buildBlockFromFields kind numStr fields
  -- Capture the source range of the `:= body` so cartograph's
  -- single-result cartouche can slice just the proof body — without
  -- this, `Decl.line_start` / `line_end` cover the whole `atlas
  -- <kind> <num> := … [/]` block including the metadata clauses
  -- above `claims := by`, which spills into the proof area.
  let fileMap ← getFileMap
  let (bodyStart?, bodyEnd?) := match body.raw.getRange? with
    | some r => (some (fileMap.toPosition r.start).line,
                 some (fileMap.toPosition r.stop).line)
    | none => (none, none)
  let block := { block with
    resultLineStart? := bodyStart?
    resultLineEnd?   := bodyEnd? }
  modifyEnv (atlasCommentaryExt.addEntry · block)
  let titleStr := block.displayName?.getD ""
  let titleStx : TSyntax `str := Syntax.mkStrLit titleStr
  let bodyWrapped : Term ←
    if isDefKindV2 kind ∨ isInstanceKindV2 kind ∨ isAbbrevKindV2 kind then pure body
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
    else if isInstanceKindV2 kind then
      expandAtlasInstance kind numStr titleStx binders doc? ty body
    else if isAbbrevKindV2 kind then
      expandAtlasAbbrev kind numStr titleStx binders doc? ty body
    else
      expandAtlasTheorem kind numStr titleStx binders doc? ty bodyWrapped
  elabCommand cmd
  -- User-supplied `@[…]` prefix attaches to the single Phase 2 decl.
  -- For empty titleStr (no `name` field), we still attach — the decl
  -- exists under the empty-string ident `«»`, which is what the user
  -- gets if they ask for attrs without a name (their problem to fix).
  applyUserAttrs attrs? (Name.mkSimple titleStr)

/-! ## Top-level elaborator -/

@[command_elab atlasDecl]
def elabAtlasDecl : CommandElab := fun stx => do
  let doc? : Option (TSyntax ``Lean.Parser.Command.docComment) :=
    let s := stx[0]
    if s.getNumArgs == 0 then none else some ⟨s[0]⟩
  let attrs? : Option Syntax :=
    let s := stx[1]
    if s.getNumArgs == 0 then none else some s[0]
  let kind := stx[3].getId.toString
  let numStr ← match atlasNumToString? stx[4] with
    | some s => pure s
    | none   => throwErrorAt stx[4] "atlas decl: malformed number"
  if kind == "axiom" then
    throwErrorAt stx[3]
      "atlas axiom: this form requires `claims : T` (no `:= body`); \
       drop the `:= ...` arm."
  let fields  := stx[6].getArgs
  -- The `("claims" optDeclSig ":=" term)?` is at stx[7] as a null node.
  -- When present: 4 children `[claims-atom, optDeclSig, :=, body]`.
  -- When absent: 0 children → default to `claims : True := by sorry`
  -- (records the textbook claim without committing to a construction).
  let claimsNode := stx[7]
  let claimsPresent := claimsNode.getNumArgs > 0
  let sigNode  : Syntax ← if claimsPresent then pure claimsNode[1]
                          else liftMacroM `(Lean.Parser.Command.optDeclSig| : True)
  let body : Term ← if claimsPresent then pure ⟨claimsNode[3]⟩
                    else liftMacroM `(by sorry)
  let binderArgs := sigNode[0].getArgs
  let binders : TSyntaxArray ``Lean.Parser.Term.bracketedBinder :=
    binderArgs.filterMap fun s =>
      if isBracketedBinderKind s.getKind then some ⟨s⟩ else none
  for s in binderArgs do
    if !isBracketedBinderKind s.getKind then
      throwErrorAt s
        "atlas decl: bare-ident binders not yet supported on `claims`; wrap as `(x : T)`"
  let optType := sigNode[1]
  let tyGroup := if optType.getNumArgs == 0 then Syntax.missing else optType[0]
  -- Phase 3 detection: body is `by <tacs>` and contains ≥ 1 `result` node.
  let isPhase3 : Bool ←
    match body with
    | `(by $tacs:tacticSeq) =>
        pure <| (tacticsOfSeq tacs.raw).any (·.getKind == ``atlasResultTac)
    | _ => pure false
  if isPhase3 then
    if tyGroup.getNumArgs ≠ 0 then
      throwErrorAt tyGroup
        "atlas decl Phase 3: `claims : T` ascription not allowed with \
         `result`-block syntax — the parent type is the conjunction of each result"
    let tacs : TSyntax ``Lean.Parser.Tactic.tacticSeq ←
      match body with
      | `(by $t:tacticSeq) => pure t
      | _ => throwError "atlas decl Phase 3: unreachable — body is not `by …`"
    elabPhase3 kind numStr doc? attrs? fields binders tacs
  else
    elabPhase2 kind numStr doc? attrs? fields binders tyGroup body

/-! ## `where`-body elaboration: class / structure / instance (#144 / #145) -/

@[command_elab atlasWhereDecl]
def elabAtlasWhereDecl : CommandElab := fun stx => do
  let doc? : Option (TSyntax ``Lean.Parser.Command.docComment) :=
    let s := stx[0]
    if s.getNumArgs == 0 then none else some ⟨s[0]⟩
  let attrs? : Option Syntax :=
    let s := stx[1]
    if s.getNumArgs == 0 then none else some s[0]
  let kind := stx[3].getId.toString
  let numStr ← match atlasNumToString? stx[4] with
    | some s => pure s
    | none   => throwErrorAt stx[4] "atlas decl: malformed number"
  unless kind == "class" ∨ kind == "structure" do
    throwErrorAt stx[3]
      s!"atlas {kind}: the `where`-body form is reserved for \
         `class` / `structure`; for `instance` use `:= body` form with \
         a structure literal; theorem-flavored / `def` kinds use \
         `:= body` form."
  let fields  := stx[6].getArgs
  -- Layout (after #146 / optDeclSig switch, +1 for attrs slot):
  --   stx[8]  = `Lean.Parser.Command.optDeclSig` — binders + optional type
  --   stx[9]  = `(extends)?` — null-kind node with 0 or 1 children
  --   stx[11] = structFields
  let sigStx      : TSyntax ``Lean.Parser.Command.optDeclSig := ⟨stx[8]⟩
  let extOptNode  := stx[9]
  let extOpt?     : Option (TSyntax ``Lean.Parser.Command.«extends») :=
    if extOptNode.getNumArgs == 0 then none else some ⟨extOptNode[0]⟩
  let whereFields : TSyntax ``Lean.Parser.Command.structFields := ⟨stx[11]⟩
  let block ← buildBlockFromFields kind numStr fields
  modifyEnv (atlasCommentaryExt.addEntry · block)
  let titleStr := block.displayName?.getD numStr
  let titleStx : TSyntax `str := Syntax.mkStrLit titleStr
  let ident   : Ident := mkIdentFrom titleStx.raw (Name.mkSimple titleStr)
  let kindLit := Syntax.mkStrLit kind
  let numLit  := Syntax.mkStrLit numStr
  let cmd ← liftMacroM <|
    if kind == "class" then
      `(@[atlas $kindLit $numLit $titleStx]
        class $ident:ident $sigStx:optDeclSig $[$extOpt?]? where $whereFields:structFields)
    else  -- structure
      `(@[atlas $kindLit $numLit $titleStx]
        structure $ident:ident $sigStx:optDeclSig $[$extOpt?]? where $whereFields:structFields)
  elabCommand cmd
  -- User-supplied `@[…]` prefix attaches to the class/structure.
  applyUserAttrs attrs? (Name.mkSimple titleStr)

/-! ## Inductive elaboration (#145) -/

@[command_elab atlasInductiveDecl]
def elabAtlasInductiveDecl : CommandElab := fun stx => do
  let doc? : Option (TSyntax ``Lean.Parser.Command.docComment) :=
    let s := stx[0]
    if s.getNumArgs == 0 then none else some ⟨s[0]⟩
  let attrs? : Option Syntax :=
    let s := stx[1]
    if s.getNumArgs == 0 then none else some s[0]
  let kind := stx[3].getId.toString
  let numStr ← match atlasNumToString? stx[4] with
    | some s => pure s
    | none   => throwErrorAt stx[4] "atlas decl: malformed number"
  unless kind == "inductive" do
    throwErrorAt stx[3]
      s!"atlas {kind}: the `where … | ctor …` form is reserved for `inductive`"
  let fields  := stx[6].getArgs
  let binders : TSyntaxArray ``Lean.Parser.Term.bracketedBinder :=
    stx[8].getArgs.map fun s => ⟨s⟩
  let tyNode  := stx[9]
  let ctors   : Array (TSyntax ``Lean.Parser.Command.ctor) :=
    stx[11].getArgs.map fun s => ⟨s⟩
  let block ← buildBlockFromFields kind numStr fields
  modifyEnv (atlasCommentaryExt.addEntry · block)
  let titleStr := block.displayName?.getD numStr
  let titleStx : TSyntax `str := Syntax.mkStrLit titleStr
  let ident   : Ident := mkIdentFrom titleStx.raw (Name.mkSimple titleStr)
  let kindLit := Syntax.mkStrLit kind
  let numLit  := Syntax.mkStrLit numStr
  let cmd ← liftMacroM <|
    if tyNode.getNumArgs == 0 then
      `(@[atlas $kindLit $numLit $titleStx]
        inductive $ident:ident $binders:bracketedBinder* where $[$ctors:ctor]*)
    else
      let tyStx : Term := ⟨tyNode[1]⟩
      `(@[atlas $kindLit $numLit $titleStx]
        inductive $ident:ident $binders:bracketedBinder* : $tyStx where $[$ctors:ctor]*)
  elabCommand cmd
  applyUserAttrs attrs? (Name.mkSimple titleStr)

/-! ## `atlas axiom` elaboration (#143)

The axiom variant. `claims (binders)* : T` — no body. `kind` is
required to be `axiom`. Emits as `@[atlas "axiom" num title] axiom
<title-ident> <binders> : T` via the shared `expandAtlasAxiom`
helper, and registers the metadata block in `atlasCommentaryExt`. -/

@[command_elab atlasAxiomDecl]
def elabAtlasAxiomDecl : CommandElab := fun stx => do
  let doc? : Option (TSyntax ``Lean.Parser.Command.docComment) :=
    let s := stx[0]
    if s.getNumArgs == 0 then none else some ⟨s[0]⟩
  let attrs? : Option Syntax :=
    let s := stx[1]
    if s.getNumArgs == 0 then none else some s[0]
  let kind := stx[3].getId.toString
  let numStr ← match atlasNumToString? stx[4] with
    | some s => pure s
    | none   => throwErrorAt stx[4] "atlas decl: malformed number"
  if kind != "axiom" then
    throwErrorAt stx[3]
      s!"atlas {kind}: this form (no `:= body`) is reserved for `atlas axiom`; \
         add a `:= body` arm or change the kind to `axiom`"
  let fields  := stx[6].getArgs
  -- Layout under `Lean.Parser.Command.declSig` (+1 for attrs slot):
  --   stx[8][0]    = null node containing `(binderIdent | bracketedBinder)*`
  --   stx[8][1]    = typeSpec = `:` + term (REQUIRED)
  let sigNode    := stx[8]
  let binderArgs := sigNode[0].getArgs
  let binders : TSyntaxArray ``Lean.Parser.Term.bracketedBinder :=
    binderArgs.filterMap fun s =>
      if isBracketedBinderKind s.getKind then some ⟨s⟩ else none
  for s in binderArgs do
    if !isBracketedBinderKind s.getKind then
      throwErrorAt s
        "atlas axiom: bare-ident binders not yet supported on `claims`; wrap as `(x : T)`"
  let ty : Term := ⟨sigNode[1][1]⟩
  let block ← buildBlockFromFields kind numStr fields
  modifyEnv (atlasCommentaryExt.addEntry · block)
  let titleStr := block.displayName?.getD numStr
  let titleStx : TSyntax `str := Syntax.mkStrLit titleStr
  let cmd ← liftMacroM <|
    expandAtlasAxiom kind numStr titleStx binders doc? ty
  elabCommand cmd
  applyUserAttrs attrs? (Name.mkSimple titleStr)

end Atlas
