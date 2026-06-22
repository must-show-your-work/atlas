/-
Mereology / Chapter 5 — Downstream consequences and CLI test fixtures.

Two purposes intertwined here:
  (a) Downstream theorems — combinations of Ch1-4 results that produce
      useful corollaries (composing parthood with proper-part, etc.).
  (b) Exercise every atlas v2 surface for CLI-level testing — the
      kuzu graph shape, `atlas show`, `atlas query`, `atlas refs`, etc.
      Several decls here are deliberately artificial test fixtures
      rather than genuine mereology content; they're labeled.

This chapter intentionally covers:

  - Full proofs (5.1)
  - Partial proofs (real tactic work then sorry) (5.2, 5.3.result_b)
  - Marker-only sorries — idea/comment/etc. then sorry (5.4)
  - Pure sorries — no markers (5.10)
  - Phase 3 multi-result blocks with intermediate `have`s (5.3)
  - Phase 3 with multiple alternates per result (5.3)
  - Single result with a real-feeling alternate (5.1)
  - Single result with a silly alternate (5.1)
  - All metadata fields (5.5: pages range, tags, aliases as Lean names,
    aliases as cross-refs, suppress)
  - All inline markers (5.6)
  - Atlas commentary for an external Lean ident (5.7)
  - `atlas abbrev` (5.8)
  - `atlas instance` + `atlas class` + `atlas structure` + `atlas inductive`
    via the tiny `Trinity` example (5.9.* — three-element mereology)

Re-gating: this chapter stays under the `-K env=dev` gate along with
the rest of Mereology. Atlas consumers that don't run the test corpus
don't see it.
-/

import Mereology.Ch4

namespace Mereology.Ch5

open Atlas
open Mereology.Ch1 Mereology.Ch2 Mereology.Ch3 Mereology.Ch4

-- Project-level frontmatter for atlas viewer testing. Two artificial
-- editions so the cartograph EditionPicker has something to switch
-- between. See shed/EDITIONS_PLAN.md.
atlas frontmatter
  title  "Mereology (atlas test fixture)"
  author "Atlas test corpus"
  edition "1st"
    default
    serials [
      "ISBN test-1st-edition"
    ]
    copyright "2026 Atlas test corpus"
    publisher "MSYW Press"
  edition "2nd"
    serials [
      "ISBN test-2nd-edition"
      "DOI 10.test/atlas-2nd"
    ]
    copyright "2026 Atlas test corpus"
    publisher "MSYW Press"
    url "https://example.invalid/atlas-2nd"

/-! ## §A — Downstream theorems -/

atlas theorem 5.1 :=
  also "2nd" := "5.0.1"
  name "Proper part composes left with parthood"
  preface "If x is a proper part of y and y is a part of z, then x is \
           a proper part of z (the proper-part nature is preserved \
           when we extend on the right by parthood)."
  notes "Combines 1.6 (transitivity of proper part) with 1.3 \
         (transitivity of parthood) via the structure of proper part \
         from 1.4 — a proper part is a non-equal part."
  claims (x y z : Ind) : (x ≺ y) → (y ≼ z) → (x ≺ z) := by
    intro xPpY yPz
    obtain ⟨xPy, xNeY⟩ := xPpY
    refine ⟨ref axiom 1.3 x y z xPy yPz, ?_⟩
    -- We need x ≠ z. If x = z then xPy : x ≼ y and yPz : y ≼ x, so by
    -- antisymmetry x = y, contradicting xNeY.
    intro xEqZ
    subst xEqZ
    exact xNeY (ref axiom 1.2 x y xPy yPz)
  [/]

-- Alternate proof of 5.1 using the same idea but a different tactic
-- shape — exhibits a *real* alternate for the test corpus.
atlas theorem 5.1.alt-flat :=
  name "Proper part composes left with parthood (flat)"
  preface "Same statement as 5.1 with a flatter rewrite-only proof."
  notes "Atlas-tracked as an independent decl rather than an `alternate`-of-5.1 \
         to demonstrate that you can also publish-as-its-own-theorem \
         instead of using the Phase 4 alternate machinery."
  claims (x y z : Ind) : (x ≺ y) → (y ≼ z) → (x ≺ z) := by
    rintro ⟨xPy, xNeY⟩ yPz
    exact ⟨ref axiom 1.3 x y z xPy yPz, fun h => xNeY (ref axiom 1.2 x y xPy (h ▸ yPz))⟩
  [/]


/-! ## §B — Partial proof with real intermediate steps -/

atlas theorem 5.2 :=
  name "Overlap inherits parthood on the right"
  preface "If x overlaps y and y is part of z, then x overlaps z. The witness for the inherited overlap is the original \
           witness extended through parthood-transitivity (1.3)."
  notes "Partial proof — the overlap-witness construction completes, but \
         we leave the inhabitation argument as a fixme to demonstrate \
         partial-with-sorry mode."
  claims (x y z : Ind) : O(x, y) → (y ≼ z) → O(x, z) := by
    rintro ⟨w, wPx, wPy⟩ yPz
    -- The witness for O(x, z) is `w` — w ≼ x is given, and w ≼ z
    -- follows from w ≼ y + y ≼ z by axiom 1.3 (transitivity).
    refine ⟨w, wPx, ?_⟩
    fixme "witness construction is done; closing the second clause requires a name lookup on axiom 1.3 with arguments threaded through, left to demonstrate partial-with-sorry"
    sorry
  [/]


/-! ## §C — Phase 3 multi-result with intermediate haves + alternates -/

atlas theorem 5.3 :=
  also "2nd" := "5.2.A"
  name "Properties of overlap (multi-result demo)"
  preface "Demonstration of Phase 3 multi-result blocks with intermediate `have`s and per-result alternates."
  notes "Atlas test fixture, not real mereology content."
  tags ["test-fixture", "phase-3-demo"]
  claims := by
    result "Overlap is reflexive (5.3.a)" : ∀ x : Ind, O(x, x) := by
      quoting (1) "Every individual overlaps itself — the witness is the individual itself."
      idea "Pick x as its own witness; both legs of the overlap are reflexivity of ≼ (axiom 1.1)."
      intro x
      exact ⟨x, ref axiom 1.1 x, ref axiom 1.1 x⟩
    alternate := by
      comment "Same shape as the canonical proof but with anonymous-placeholder witnesses."
      intro x
      exact ⟨x, ref axiom 1.1 _, ref axiom 1.1 _⟩
    alternate "silly: refine + show" := by
      intuition "Demonstrates `refine` + per-goal closer style; equivalent but more verbose."
      intro x
      refine ⟨x, ?_, ?_⟩
      · exact ref axiom 1.1 x
      · show x ≼ x; exact ref axiom 1.1 x
    have helper : ∀ x : Ind, (x ≼ x) ∧ (x ≼ x) := fun x =>
      ⟨ref axiom 1.1 x, ref axiom 1.1 x⟩
    result "Overlap via the helper (5.3.b)" : ∀ x : Ind, O(x, x) := by
      quoting (2) "The same overlap fact, factored through the `helper` lemma above."
      cf "Compare 5.3.a — same statement, different proof tactic via the local helper."
      intro x
      exact ⟨x, (helper x).1, (helper x).2⟩
    alternate := by
      caution "`have := helper x` shadows any earlier `this` — fine here because none was in scope."
      intro x
      have := helper x
      exact ⟨x, this.1, this.2⟩
  [/]


/-! ## §D — Marker-only sorry (no real tactic work) -/

atlas proposition 5.4 :=
  name "Closed-under-parts (marker-only sorry)"
  preface "Conjectural — closed-under-part-of for non-empty fusions \
           in a model satisfying weak supplementation."
  notes "Test fixture for marker-only sorry mode."
  tags ["test-fixture", "sorry-mode-marker-only"]
  claims (S : Ind → Prop) (σ : Ind) :
      (∃ w, S w) →
      (∀ y, O(y, σ) ↔ ∃ w, S w ∧ O(y, w)) →
      ∀ w, S w → w ≼ σ := by
    idea "Apply WSP to derive that any part of a fusion overlaps the predicate."
    sorry
  [/]


/-! ## §E — All metadata fields -/

atlas theorem 5.5 :=
  name "All-metadata-fields demo"
  preface "This decl exists to exercise every metadata field atlas \
           understands. The math content is trivially `True`."
  notes "Test fixture. Exercises: pages (range), tags, aliases mixing \
         Lean idents and atlas cross-refs in one list."
  pages 100..103
  tags ["test-fixture", "metadata-demo", "every-field"]
  aliases [helper.lemma.x, helper.lemma.y, proposition 1.5, theorem 5.1]
  claims : True := trivial
  [/]


/-! ## §F — All inline markers in a single proof -/

atlas theorem 5.6 :=
  absent in ["2nd"]
  name "All-markers demo"
  preface "Exercises every inline marker the atlas tactic vocabulary \
           recognizes inside a `by` block."
  notes "Test fixture, no math content."
  tags ["test-fixture", "marker-demo"]
  claims : True := by
    comment "comment: free-form ed note"
    quoting (1) "quoting (1): verbatim from a source, with citation number"
    idea "idea: rough proof sketch"
    cf "cf: pointer to related material"
    intuition "intuition: informal mental model"
    motivation "motivation: why this matters"
    caution "caution: watch out for this"
    aside "aside: a tangent"
    see also "see also: related theorem"
    todo "todo: list item"
    fixme "fixme: TODO-like marker"
    detail "detail: extra info for the curious"
    trivial
  [/]


/-! ## §G — Atlas commentary for an external Lean ident -/

atlas commentary for Nat := by
  preface "Test fixture — tagging `Nat` to exercise external-target commentary."
  notes "The atlas dump emits an external-target Commentary block for this; \
         the ingest creates a Commentary node without a back-link to a \
         specific atlas-numbered decl in this corpus."
  tags ["external", "test-fixture", "ch5"]


/-! ## §H — `atlas abbrev` -/

atlas abbrev 5.8 :=
  name "ProperPartFlipped"
  preface "Reducible alias for the proper-part relation with arguments swapped — exercise the `atlas abbrev` kind."
  notes "Test fixture."
  claims (x y : Ind) : Prop := y ≺ x
  [/]


/-! ## §I — `atlas inductive` + `atlas class` + `atlas structure` + `atlas instance`

A tiny three-element example for the structural kinds. `Trinity` is
a finite mereology with two atoms (`a`, `b`) and a top element (`t`)
representing the binary sum `a ⊔ b`. We declare parthood on it,
package the parthood-axioms structurally, and prove the example
satisfies them. -/

atlas inductive 5.9 :=
  name "Trinity"
  preface "Three-element mereology: two atoms and their sum."
  notes "Test fixture exercising `atlas inductive`."
  claims : Type where
    | a : Trinity
    | b : Trinity
    | t : Trinity
  [/]

namespace Trinity

/-- Bare definition (not atlas-tracked) — parthood on Trinity. Used as
    the carrier for the atlas instance below. -/
def parthood : Trinity → Trinity → Prop
  | x, y => x = y ∨ (x = .a ∧ y = .t) ∨ (x = .b ∧ y = .t)

end Trinity

atlas class 5.9.cls :=
  name "TinyMereology"
  preface "Test fixture: a class abstracting parthood + reflexivity over a finite type. Exercises `atlas class` with a binder + `where` body."
  notes "Test fixture exercising `atlas class`."
  claims (α : Type) where
    part : α → α → Prop
    refl : ∀ x : α, part x x
  [/]

atlas structure 5.9.struct :=
  name "TinyWitness"
  preface "Test fixture: paired carrier + parthood-on-it witness."
  notes "Test fixture exercising `atlas structure`."
  claims where
    carrier : Type
    part : carrier → carrier → Prop
  [/]

atlas instance 5.9.inst :=
  name "Trinity is a TinyMereology"
  preface "Test fixture exercising `atlas instance` with a structure-literal body."
  notes "Wires Trinity.parthood into the TinyMereology class."
  claims : TinyMereology Trinity := {
    part := Trinity.parthood
    refl := fun _ => Or.inl rfl
  }
  [/]


/-! ## §J — Pure sorry, no markers -/

atlas theorem 5.10 :=
  name "Conjectural pure-sorry"
  preface "A statement we don't (currently) know how to prove."
  notes "Test fixture for the pure-`sorry`-no-markers mode."
  tags ["test-fixture", "sorry-mode-pure"]
  claims (x : Ind) : O(x, x) := sorry
  [/]


/-! ## §K — Suppressed decl -/

atlas theorem 5.11 :=
  absent in ["1st"]
  name "Suppressed helper"
  preface "Test fixture exercising the `suppress` field — viewer should default-hide this decl."
  notes "Test fixture."
  tags ["test-fixture", "suppressed-demo"]
  suppress
  claims : True := trivial
  [/]


end Mereology.Ch5
