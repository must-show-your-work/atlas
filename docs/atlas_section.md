# atlas section — book-fidelity grouping with heterogeneous results

## Problem

Today's Phase 3 forces every sub-`result` inside a single `atlas <kind>
<num> := … claims := by result … result …` block to share the parent's
kind. That works for "five lemmas under one heading" (`atlas lemma 1.2.B`
with sub-results 1.2.B.a, .b, …) but breaks when a book section
introduces a **bundle of conceptually-related artifacts of different
kinds**:

- A `def` (a construction)
- A `theorem` about that construction
- A `def` of a related predicate
- An example demonstrating it (another construction + theorem)

In Vakil §1.1.15 alone we get: `Functor.comp` (def), associativity
(lemma), `Functor.Faithful` / `Functor.Full` (defs), inclusion-faithful
(lemma), forgetful-Vec-functor (def), forgetful-faithful-not-full
(lemma). The book groups all of this under heading 1.1.15. Today's atlas
forces each into its own decl with an invented dotted suffix
(`.1`, `.1.assoc`, `.2`, `.3`, `.4`, `.5.vec_forgetful`, etc.).

An audit across HighTide:

| Metric                                       | Count | % of 51 |
| -------------------------------------------- | ----- | ------- |
| Total atlas decls                            | 51    | —       |
| Four-level deep (≥4 dots)                    | 36    | 71%     |
| Non-empty preface                            | 28    | 55%     |
| **Both** — "limitation tax" sites            | **16**| **31%** |

Roughly a third of existing atlas decls are paying this tax. Every
multi-concept section (1.1.1, 1.1.3, 1.1.10, 1.1.11, 1.1.13, 1.1.15,
1.1.B.3) hits it.

The dots leak Lean's "every decl has one kind" requirement into atlas's
numbering — which is supposed to *mirror the book*. The book doesn't
distinguish; atlas shouldn't either.

## Design — `atlas section`

A new top-level kind whose claims-block contains:
- An optional `variables := …` line declaring binders scoped to the
  block (the lifecycle of `(← getScope).varDecls` but local).
- Zero or more `result <kind> "title" binders* : type := body` lines —
  each carries its own kind and emits as its own standalone decl.
- Zero or more `have h : T := body` lines (intermediate steps; not
  registered as atlas results, available to later results).
- No parent claim type. The parent decl is a **metadata-only marker** —
  no `conjType`, no `⟨…,…⟩` body, no Prod/PProd/And construction.

### Syntax sketch

```lean
atlas section 1.1.15 :=
  name "Functor Composition and Variations"
  page 7
  preface "… Vakil's prose for §1.1.15 …"
  notes "… authorial commentary if any …"
  claims := by
    variables (A B C D : Type*) [Category A] [Category B] [Category C] [Category D]

    result definition "Functor.comp" (F : A ⥤ B) (G : B ⥤ C) : A ⥤ C := {
      obj := fun X => G (F X)
      map := G.map ∘ F.map
      …
    }

    result lemma "Composition is associative" (F G H) :
      H ∘ (G ∘ F) = (H ∘ G) ∘ F := by rfl

    result definition "Functor.Faithful" (F : A ⥤ B) : Prop :=
      ∀ a a' : A, Function.Injective (@F.map a a')

    result definition "Functor.Full" (F : A ⥤ B) : Prop :=
      ∀ a a' : A, Function.Surjective (@F.map a a')

    result lemma "Inclusion is faithful"
      (S : Subcategory A) : S.inclusion is faithful := by …

    have fg_aux : ∀ k [Field k], … := by …  -- intermediate, no result decl

    result definition "Vec.forgetful" {k : Type} [Field k] :
      Vec k ⥤ Type := { … }

    result lemma "Vec.forgetful is faithful, not full"
      {k : Type} [Field k] :
      Vec.forgetful (k := k) is faithful ∧ ¬ Vec.forgetful (k := k) is full
      := by …
  [/]
```

### Semantics

**Parent (`1.1.15`)**: registers in `atlasCommentaryExt` with the
section's metadata. Emits a **stub** decl — likely
`def «Functor Composition and Variations» : Unit := ()` or similar — so
downstream tooling that expects a Lean identity for the parent
(`byKindNumber` lookups, the panels marker, etc.) still finds one. The
stub's contents are irrelevant; the *metadata* is the artifact.

Alternative: no stub at all, just metadata in the env extension. Less
intrusive but breaks anything currently grepping for `«parent-title»`
as a real decl. Resolve during implementation.

**Sub-results**: each `result <kind> "title" binders : ty := body` emits
exactly as a Phase 2 decl of its own kind — same machinery as today's
single-result atlas decls, plus the title alias and atlas-number alias
generation. Sub-result numbering still auto-assigns letters
(`1.1.15.a`, `1.1.15.b`, …) when not explicitly numbered; explicit
`result <kind> 1.1.15.5 …` still works.

**Variables**: `variables := <bracketedBinder>*` declares binders scoped
to the **entire claims block**. Implementation-wise this can desugar to
a fresh `variable` command emitted before the first `result` and a
matching `clear`/scope-restore after the last — but cleaner is to
attach the binders directly to each `result`'s emission (the
`subAllBinders := variables ++ result.binders` pattern). The
sub-results are emitted as independent decls so there's no need to keep
the binders "open" between them; the explicit splice keeps hygiene
intact.

**`have` lines**: pure tactic steps. Their `term` is type-checked but
no atlas decl is emitted. They go into a local context that subsequent
`result` bodies can `exact …` or otherwise reference. (Same role as
today's intermediate haves in the shared-prefix path; this generalizes
it to the independent path.)

### Atlas number conventions

`atlas section 1.1.15` registers the book section as the *primary* atlas
entry — viewers display its preface / notes / aliases as the section
landing page. Sub-results live at `1.1.15.a`, `1.1.15.b`, ….

Where a sub-result deserves an authorial title (`Functor.Full`,
`Functor.comp`), the title-alias path emits `def Functor.Full := …`
exactly as today's Phase 3 does.

The dotted-named forms that already exist (`1.1.15.1.assoc`,
`1.1.10.subcat`, …) get **migrated** to the new shape. Migration is
mechanical — each existing `atlas <kind> 1.1.X.<suffix>` becomes a
`result <kind> "…"` line inside the parent `atlas section 1.1.X`.

## Atlas-side changes

| File | Change |
| --- | --- |
| `Atlas/Decl.lean` | `atlas section` command parser; `variables` and per-result-kind extensions to the existing `result` tactic syntax; `elabPhase3` branches for the "no parent content" case (skip `buildParentType` / `parentBody`, emit stub decl only) |
| `Atlas/Number.lean` | Add `"section"` to `atlasKindLit` so `atlas alias section 1.1.15 => …` parses (low-value but consistent) |
| `Atlas/Basic.lean` | `byKindNumber` already keys on `"kind/num"` — section's kind goes in unchanged. Sub-results record their *own* kind (different from parent's). This is already how the index works for cross-kind cases like dotted suffixes, so no schema change |
| `Atlas/Commentary.lean` | `CommentaryBlock` doesn't need new fields; the section's metadata fits today's shape |
| `Atlas/Dump.lean` | Section's parent emits a "section" entry in the JSON; sub-results emit as today. Cartograph viewer needs to render section vs leaf differently — that's a follow-up |
| `Atlas/Command.lean` | Probably no change — `expandAtlasTheorem` / `expandAtlasDef` etc. are reused per sub-result; the section's stub uses a minimal command |

## Migration — the 16 affected sites

Mechanical sweep across the audit list:

```
1.1.1.cat / .isomorphism / 1.1.1.1    → atlas section 1.1.1
1.1.3.vec                              → atlas section 1.1.3 (currently 1 leaf; consider whether the section wrap is worth it for singletons)
1.1.10.subcat / .inclusion             → atlas section 1.1.10
1.1.11.functor / .1 / .identity_functor → atlas section 1.1.11
1.1.13.1                                → atlas section 1.1.13 (1 leaf)
1.1.15.1 / .1.assoc / .2 / .3 / .4 / .5 → atlas section 1.1.15
1.1.B.3                                 → atlas section 1.1.B (depends on other 1.1.B.* presence)
```

Singletons (`1.1.3.vec`, `1.1.13.1`) — debatable whether they need the
section wrap. Probably yes for consistency, even if there's only one
result; the section preface holds Vakil's section-intro paragraph that
doesn't belong on the leaf decl.

## Open questions

1. **Parent stub kind**. `def parent : Unit := ()` is safe but useless.
   Worse: it occupies a Lean identifier that we may want for something
   else. Better: register the parent purely in `atlasCommentaryExt`
   with no Lean decl at all. The cost is auditing downstream code for
   `getConstInfo parentName` calls — they exist for alias resolution
   and for the `with_atlas_panels` macro. Likely a per-call-site
   decision: emit the stub only when needed.

2. **`variables` syntax overlap**. Lean has `variable` as a top-level
   command. Using `variables` (plural) inside `claims := by` avoids the
   token collision and signals "this is the atlas-scoped form, not the
   Lean keyword". Alternative: `with` clause on `claims := by with (A
   B : …) (F : A ⥤ B) := by result …` — more compact but less
   discoverable.

3. **Per-result `result <kind>` parsing**. The kind word must be a
   `name` (`lemma`, `definition`, `theorem`, etc.) but several of these
   are Lean keywords. Reuse `atlasKindLit` from `Atlas/Number.lean`
   which already handles this bypass.

4. **Atlas alias from outside the section**. `atlas alias 1.1.15.b =>
   Functor.Full` still works because the sub-result decl exists with
   the section's chosen identity. No alias changes needed.

5. **Backwards compatibility**. Existing `atlas <kind> 1.1.X := …
   claims := by result …` decls (Phase 3, single-kind) keep working —
   `atlas section` is purely additive. We *can* deprecate single-kind
   Phase 3 once HighTide is fully migrated, but no rush.

6. **`have` vs result-without-side-effects**. A `result lemma "…" : T
   := by …` whose proof matters but whose statement is uninteresting
   could be confused for a `have`. Solution: documentation. The
   semantic line is whether the artifact should be addressable from
   atlas's outside (then `result`, gets a decl + URL) or only inside
   this proof (then `have`).

7. **Universe scoping inside `variables`**. If `variables`
   accepts `universe u v` declarations, those get scoped to the
   section's emissions only. Whether to support this depends on
   whether universe pinning per-section is desired — for now,
   probably yes; it sidesteps the file-level `universe v` issue.

## Effort estimate

- **Atlas-side implementation**: 1 day for syntax + elab + the
  no-parent-content branch + per-result kind dispatch. Plus testing.
- **Migration**: 2–4 hours for the mechanical sweep across 16
  sites + verifying high-tide still builds.
- **Cartograph viewer follow-up** (rendering section vs leaf): not
  blocking; can ship atlas + HighTide changes first.

## Why this is the right shape

The atlas number is a *citation into the book*. The book uses headings,
not Lean-imposed taxonomic suffixes. Forcing four-level decl numbering
because Lean wants distinct identifiers for `def` vs `theorem` is
exactly the kind of leak `atlas` was built to *prevent* — atlas exists
so the proof artifact mirrors the book artifact. Today, ~31% of
HighTide pays a tax that contradicts atlas's reason for being.

`atlas section` restores the invariant: one book section, one atlas
entry, however many Lean decls underneath as the formalization
requires.

## Future: inline prose syntax (`result … prose <pattern>`)

Today, scoped prose macros (`F is full → Functor.Full F`, etc.) are
declared *adjacent to* the atlas section that defines their target
predicate but live as their own `scoped syntax` + `scoped macro_rules`
commands. Three problems with this split:

1. The pattern → target binding lives in a different lexical block from
   the target's definition. To rename `Functor.Full`, you touch *two*
   sites; nothing in the file structure links them.
2. The prose-syntax dirt (the `Lean.mkIdent` plumbing for lazy
   resolution — see §"Macros and Lazy Resolution" below) leaks into
   files that are otherwise pure citation.
3. Graph tooling — the cartograph viewer, atlas commentary blocks —
   sees the alias edge `Functor.Full ↦ 1.1.15.b` but doesn't know that
   `is full` is the *prose* form. No way to surface "Vakil's phrase for
   this is …" in the UI.

Proposed sugar: `result … prose <pattern>` clause that desugars to
scoped syntax + macro_rules, registered as part of the sub-result's
metadata in `atlasCommentaryExt`.

```lean
result definition "**faithful** if …" as Functor.Faithful
  prose F " is faithful"
  (F : A ⥤ B) : Prop := ∀ a a', F.map is injective

result definition "Fully Faithful Functors" as Functor.FullyFaithful
  prose F " is fully faithful"
  (F : A ⥤ B) : Prop := (F is full) ∧ (F is faithful)
```

Each `prose` clause:
- Generates `scoped syntax:50 term:51 " is " "<atoms>" : term` matching
  the pattern (with the `term` slot wherever the pattern's `term` var
  sits).
- Generates `scoped macro_rules | \`(<pattern>) => return (← \`($(Lean.mkIdent target) $term))`
  using the lazy mkIdent form so the macro is order-independent.
- Adds the prose pattern as an entry on the sub-result's
  `CommentaryBlock` (new field `prosePatterns : Array String`) so the
  cartograph viewer can render "Prose: F is faithful" alongside the
  Lean signature.

Open questions:
- **Pattern syntax**. Probably reuse Lean's notation pattern format
  (`prose F " is faithful"` parses as a sequence of term-position
  variables + string-literal atoms).
- **Multiple prose forms per result**. `Functor.Full` could have
  both `F is full` and `F is surjective on hom-sets` (Vakil's wordier
  variant). Allow `prose` to repeat or take a list.
- **Cross-decl prose**. `is fully faithful` is a *combination* — it
  references `Functor.Full ∧ Functor.Faithful` derived from two
  different sub-results. The prose clause would need to be attachable
  to derived predicates, not just to direct atlas-decl targets. Maybe
  per-section "extras" or just allow `prose` on any result.

This is a follow-up — current atlas-section is fully functional with
hand-rolled scoped macros — but worth tracking as the next ergonomic
step in the same direction: keep book-citation content together,
push Lean infrastructure into the wrapping mechanism.

## Macros and lazy resolution (sidebar)

For prose syntax to work across an entire `atlas section` block —
including referring to predicates created later in the same block —
`scoped macro_rules` must use Lean's `Lean.mkIdent` at expansion time
rather than baking the target name into the quotation. Otherwise:

- `\`($F is full) => \`(Functor.Full $F)` binds the RHS `Functor.Full`
  identifier at macro_rules definition time using current-namespace
  lookup. If the alias doesn't exist yet (because it's created later
  in the section's elaboration), the binding fails silently.

- `\`($F is full) => return (← \`($(Lean.mkIdent \`Functor.Full) $F))`
  builds the identifier at expansion time. Lean's name resolution
  fires when the macro fires, looking up `Functor.Full` against the
  env state at that point — which by then includes the alias.

The mkIdent form has the side benefit of letting prose macros live in
a single `Conventions.lean`-style file and be reused across chapters
without re-declaration per atlas section.
