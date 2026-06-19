/-
Smoke test for the top-level `Atlas` module. Defines a trivial
proposition via the macro and references it via both the elab term and
the French-quoted title to exercise the full pipeline (macro → attribute
→ env extension → reference lookup).

Delete or extend as the real migration progresses.
-/

import Mathlib.Tactic.Lemma
import Atlas

open Atlas

namespace AtlasTest

-- Coexistence: bare Mathlib `lemma` / Lean `axiom` parse correctly even
-- with `Atlas` imported. This is the side-by-side guarantee that lets a
-- mixed codebase migrate to `atlas lemma` / `atlas axiom` incrementally
-- without breaking call sites that haven't been touched yet.
lemma bare_simple : True := trivial
lemma bare_with_binder {n : Nat} : n = n := rfl
lemma bare_dotted.qualified {n : Nat} (h : n = n) : n = n := h
axiom bare_axiom : ∀ n : Nat, n + 0 = n

atlas proposition 0.1 :=
  name "Reflexivity of Equality on Nat"
  claims : ∀ n : Nat, n = n := by intro _; rfl

-- Reference by elab term:
example : ∀ n : Nat, n = n := proposition 0.1

-- Reference by French-quoted title:
example : ∀ n : Nat, n = n := «Reflexivity of Equality on Nat»

-- Binder pass-through — `{n : Nat}` and `(h : ...)` survive the macro.
atlas lemma 0.2 :=
  name "Equality is symmetric for Nat"
  claims {a b : Nat} (h : a = b) : b = a := by rw [h]

-- For `atlas lemma`/`atlas theorem`/`atlas axiom` refs, use either the
-- uniform `ref <kind> <num>` form (recommended) or the French-quoted
-- title. (`ref` is the leading-token for term-position atlas references;
-- `atlas` couldn't double as a term-position keyword without conflicting
-- with the command form they both lead.)
example {x y : Nat} (heq : x = y) : y = x := ref lemma 0.2 heq
example {x y : Nat} (heq : x = y) : y = x := «Equality is symmetric for Nat» heq

-- Mixed positional + implicit binders, def kind.
atlas definition 0.3 :=
  name "Square of a Nat"
  claims (n : Nat) : Nat := n * n

#eval definition 0.3 7  -- expects 49

-- Theory-style lemma: every atlas decl must carry a number. The 3-part
-- `chapter.level.index` form is for theory lemmas without a book ref.
atlas lemma 0.0.1 :=
  name "Addition associativity (Nat)"
  claims (a b c : Nat) : a + b + c = a + (b + c) := by ac_rfl

atlas lemma 2.0.1 :=
  name "Three-part-numbered theory lemma test"
  claims (n : Nat) : n + 0 = n := by simp

example (n : Nat) : n + 0 = n := ref lemma 2.0.1 n
example (a b c : Nat) : a + b + c = a + (b + c) := ref lemma 0.0.1 a b c
-- The uniform form works for non-conflicting kinds too:
example : Nat := ref definition 0.3 5
example : ∀ n : Nat, n = n := ref proposition 0.1
-- French-quoted title still works as a fallback / disambiguator:
example (n : Nat) : n + 0 = n := «Three-part-numbered theory lemma test» n

#check «Addition associativity (Nat)»

-- Deep-dot syntax via the custom Parser: bare serial-code IDs of any
-- shape work, including the previously-blocked `<digit>.<letter>`
-- boundaries that tripped Lean's standard tokenizer.
atlas lemma 3.4         := name "depth-2 num.num"                                   claims : True := trivial
atlas lemma 3.0.5       := name "depth-3 num.num.num"                               claims : True := trivial
atlas lemma 3.0.5.a     := name "depth-4 with num.letter boundary — formerly blocked" claims : True := trivial
atlas lemma 3.Theory.5  := name "ident-section, num end — formerly blocked"         claims : True := trivial
atlas lemma 3.Theory.5.a := name "5-part with internal num.letter — formerly blocked" claims : True := trivial
atlas exercise 3.Review.3 := name "bare chapter.section.exNum"                       claims : True := trivial
atlas exercise 3.Review.3.a := name "with bullet"                                    claims : True := trivial
atlas exercise 3.Review.3.a.i := name "Greenberg's full serial-code shape"           claims : True := trivial
atlas axiom B.4.i :=
  name "Greenberg axiom B-4(i) — formerly required brackets"
  claims : True
  [/]
#check @«Greenberg axiom B-4(i) — formerly required brackets»

example : True := ref lemma 3.Theory.5
example : True := ref lemma 3.Theory.5.a
example : True := ref exercise 3.Review.3.a.i
example : True := ref axiom B.4.i

/-! ## `atlas commentary for <ident>` — external-target commentary tests

Phase 1 of atlas v2 (#135). The new form lets us attach metadata to any
constant in the environment — including mathlib decls — without
modifying that decl's source. Build-time smoke tests only here; the
end-to-end "see it in kuzu" demonstration lives in high-tide.

The `atlas commentary` syntax is `scoped` (visible only when `Atlas`
is open), so we open it for the rest of this section.
-/

open Atlas

-- Attach commentary to a HighTide-owned-style decl (here we just use
-- a local `trivial_true` to stand in for any owned decl).
def trivial_true : True := trivial

atlas commentary for trivial_true := by
  preface "A trivial truth — exists as the target of an external-commentary smoke test."
  tags ["smoke-test", "v2-phase-1"]

-- Attach commentary to a Lean-core decl (no mathlib import needed).
-- `True` is one of the most stable identifiers in the Lean environment,
-- so this is a safe target for the test.
atlas commentary for True := by
  preface "Vacuous truth — the trivial proposition with a single constructor."
  tags ["lean-core", "v2-phase-1"]

-- Mathlib-decl targets are tested from high-tide, where mathlib is fully
-- resolved as a dep. See the Phase 1 MVP demonstration:
-- `high-tide/HighTide/...` — `atlas commentary for Equiv.Perm := by ...`.

-- Failure mode: unresolvable identifier surfaces a clear error.
-- (Uncomment to verify the error message:
--   atlas commentary for NoSuchIdent := by preface "..."
-- )

/-! ## v2 unified atlas decl form smoke tests (#137 / Phase 2)

The body-bearing forms — theorem-flavored kinds (exercise/lemma/etc.)
and definition. Axiom form is deferred to a follow-on.
-/

-- exercise-flavored: emits a theorem under the hood.
atlas exercise 2.0.1 :=
  name "v2 exercise smoke test"
  page 1
  preface "Trivial exercise — exists to exercise the v2 decl form's metadata + claims pipeline."
  tags ["v2-phase-2", "smoke"]
  claims : True := True.intro
  [/]

-- lemma-flavored with binders. The terminator is optional; omitted here.
atlas lemma 2.0.2 :=
  name "v2 lemma with binders smoke test"
  preface "Same as 2.0.1 but exercises binders + multi-line metadata."
  pages 2..3
  tags ["v2-phase-2", "smoke", "binders"]
  claims (n : Nat) : n + 0 = n := by simp

-- definition kind: emits a def. No with_atlas_panels wrap.
atlas definition 2.0.3 :=
  name "v2 definition smoke test"
  preface "Returns 42."
  claims : Nat := 42
  [/]

-- Reference test: the emitted Lean names should be the French-quoted titles.
example : True := «v2 exercise smoke test»
example : ∀ n, n + 0 = n := «v2 lemma with binders smoke test»
example : Nat := «v2 definition smoke test»

-- No-type-ascription form. `claims := body` defaults the type to True —
-- useful for prose-only exercises that don't have a formal claim.
atlas exercise 2.0.4 :=
  name "v2 no-type-ascription smoke test"
  preface "Exercise body is just a comment; no formal claim."
  claims := trivial
  [/]

example : True := «v2 no-type-ascription smoke test»

/-! ## v2 multi-result `claims := by result ... result ... [/]` (#140 / Phase 3)

Each `result` becomes its own atlas decl with auto-numbering. Parent
decl is the conjunction. Intermediate `have`s pass through and are
visible to subsequent results in the parent's conjunction proof.
Explicit num overrides advance the counter past the explicit letter.
-/

-- Note: `result` tactic syntax is rewritten by the command elab, so
-- the original positions look unreached/unused to Mathlib's tactic
-- linters. AtlasTest doesn't import those linters, so they're not
-- registered — consumers that do import Mathlib will need to disable
-- `linter.unreachableTactic` / `linter.unusedTactic` for Phase 3 decls.
atlas exercise 2.0.5 :=
  name "v2 Phase 3 smoke test (parent)"
  claims := by
    result "First sub-claim" : True := trivial
    alternate := by exact True.intro
    alternate "another way" := by trivial
    result "Second sub-claim" : ∀ n : Nat, n + 0 = n := by intro n; simp
    have intermediate : True := trivial
    -- cross-result scope: this body references the prior `have` AND
    -- a prior result (via its synthetic local have-name). The Phase 3
    -- macro inlines the prefix of haves into the sub-result's body so
    -- both are in scope at standalone-elab time, not just visually in
    -- the InfoView via the parent.
    result 2.0.5.d "Explicit-num sub-claim — skips to .d" : True := by
      have _ := intermediate         -- prior intermediate have
      have _ := «2.0.5.a»            -- prior result, by its synth local name
      trivial
  [/]

-- Parent is the conjunction:
example : True ∧ (∀ n : Nat, n + 0 = n) ∧ True := «v2 Phase 3 smoke test (parent)»
-- Sub-results are accessible by the uniform `ref <kind> <num>` form:
example : True := ref exercise 2.0.5.a
example : ∀ n : Nat, n + 0 = n := ref exercise 2.0.5.b
example : True := ref exercise 2.0.5.d
-- Phase 4 alternates — auto-numbered `<prev>.alt<N>`, separate atlas
-- nodes pointing back at the canonical result via `alternateOf`.
example : True := ref exercise 2.0.5.a.alt1
example : True := ref exercise 2.0.5.a.alt2
example : True := «another way»   -- named alternate by French-quote
-- And by their French-quoted titles:
example : True := «First sub-claim»
example : ∀ n : Nat, n + 0 = n := «Second sub-claim»

/-! ## v2 `atlas axiom` form (#143 / Phase 2 follow-on)

Body-less variant — `claims : T` with no `:= body`. Kind must be
`axiom`; type is required. Distinct command syntax (`atlasAxiomDecl`)
keeps the body-having Phase 2/3 elab path untouched.
-/

atlas axiom 2.0.6 :=
  name "v2 axiom smoke test"
  preface "A trivial axiom — exercises the body-less `atlas axiom` form."
  tags ["v2-phase-2", "smoke", "axiom"]
  claims (n : Nat) : n + 0 = n
  [/]

-- Referenceable by uniform form, French-quote, AND by Lean as an axiom:
example (n : Nat) : n + 0 = n := ref axiom 2.0.6 n
example (n : Nat) : n + 0 = n := «v2 axiom smoke test» n
#check @«v2 axiom smoke test»

/-! ## v2 `where`-body decls: class / structure (#145) and instance (#144)

Class / structure use the new `atlasWhereDecl` syntax with
`(binders)* (: T)? where <structFields>` body. `extends` is deferred
to a follow-on (#146).

Instance uses the existing Phase 2 `:= body` form with `instance`
kind, dispatching to `expandAtlasInstance`. For instance fields,
write the body as a structure literal `{ field := val }`.
-/

atlas class 2.0.7 :=
  name "v2 class smoke test (Foo)"
  preface "Trivial class with one field."
  claims (α : Type) where
    bar : α → α
  [/]


atlas structure 2.0.8 :=
  name "v2 structure smoke test (Baz)"
  claims (n : Nat) where
    val : Nat
    bound : val ≤ n
  [/]

atlas instance 2.0.9 :=
  name "v2 instance smoke test (Foo Nat)"
  claims : «v2 class smoke test (Foo)» Nat := { bar := fun n => n + 1 }
  [/]

-- #146: extends clause smoke tests — class extending class, structure
-- extending structure. Splicing `optDeclSig` + the optional extends
-- node as single syntax units sidesteps the macro-quote
-- "more binders?" position problem the inline shape hit.
atlas class 2.0.7.ext :=
  name "v2 class smoke test (FooExt)"
  preface "Class extending Foo; exercises the optDeclSig + extends + where shape."
  claims (α : Type) extends «v2 class smoke test (Foo)» α where
    baz : α
  [/]

atlas structure 2.0.8.ext :=
  name "v2 structure smoke test (BazExt)"
  claims (n : Nat) extends «v2 structure smoke test (Baz)» n where
    extra : Nat
    extra_bound : extra ≤ n
  [/]

#check @«v2 class smoke test (FooExt)»
#check @«v2 structure smoke test (BazExt)»

-- #150: `atlas abbrev` — emits a reducible alias.
atlas abbrev 2.0.11 :=
  name "NatAlias"
  preface "Trivial abbrev — exercises the v2 atlas abbrev kind."
  claims : Type := Nat
  [/]

-- The abbrev is reducible, so NatAlias and Nat are definitionally
-- equal — `(0 : NatAlias)` typechecks because NatAlias unfolds to Nat.
example : NatAlias := 0
example : NatAlias = Nat := rfl
#check @NatAlias

-- All three are accessible by atlas-num via `ref` AND by French-quote.
#check @«v2 class smoke test (Foo)»
#check @«v2 structure smoke test (Baz)»
#check @«v2 instance smoke test (Foo Nat)»
example : «v2 class smoke test (Foo)» Nat := ref instance 2.0.9
example : Nat := («v2 instance smoke test (Foo Nat)»).bar 41

/-! ## v2 `inductive` decl (#145) -/

atlas inductive 2.0.10 :=
  name "Tree"
  preface "Simple binary-tree inductive — emitted name is `Tree`, so \
           constructors below can refer to it as `Tree`."
  claims (α : Type) : Type where
    | leaf : Tree α
    | node : α → Tree α → Tree α → Tree α
  [/]

#check @Tree
example : Tree Nat := .leaf
example : Tree Nat := .node 1 .leaf .leaf

end AtlasTest
