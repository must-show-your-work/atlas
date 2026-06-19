// Kuzu schema for the Geometry theorem graph.
// Re-runnable: ingest.py drops and recreates before each load.

CREATE NODE TABLE Decl(
    name STRING PRIMARY KEY,
    kind STRING,
    type_raw STRING,
    type_pp STRING,
    doc STRING,
    namespace STRING,
    file STRING,
    line_start INT64,
    line_end INT64,
    // Column ranges from `findDeclarationRanges?` — pair with the line
    // range for byte-precise source locations / click-to-source.
    column_start INT64,
    column_end INT64,
    has_sorry BOOLEAN,
    is_proposition BOOLEAN,
    is_noncomputable BOOLEAN,
    // Mining surface #7 (v1): structured type-signature pieces.
    // `arity` = number of leading ∀/→ binders. `head_symbol` = the
    // applied head of the conclusion (empty string when the head is
    // a sort, literal, or otherwise not a const).
    arity INT64,
    head_symbol STRING,
    // Mining surface #6: transitive axiom dependencies. Comma-joined
    // axiom names walked from the value (and type). Includes Lean
    // foundational axioms (`propext`, `Classical.choice`, `Quot.sound`,
    // `sorryAx` for in-progress proofs) plus all user-declared axioms
    // reached. `axiom_count` is the cardinality of that set; useful as
    // a "trust depth" / "is this provable from current axioms" gauge.
    axiom_deps STRING,
    axiom_count INT64,
    // Mining surface #9: structure / class `extends` parents.
    // Comma-joined parent decl names; empty for non-structure decls.
    extends STRING,
    // Atlas attribute metadata (nullable; populated when @[atlas …] is set
    // — typically via the `atlas <kind>` command macros in Atlas.lean).
    atlas_kind STRING,
    atlas_number STRING,
    atlas_title STRING
);

CREATE NODE TABLE Module(
    name STRING PRIMARY KEY,
    file STRING
);

CREATE NODE TABLE Tactic(
    name STRING PRIMARY KEY
);

// Per-occurrence tactic instance with pre-state goal count (#8).
// One Occurrence node per source line of a tactic. Linked from the
// Decl that owns the proof and to the Tactic by name.
CREATE NODE TABLE TacticOccurrence(
    id STRING PRIMARY KEY,
    decl STRING,
    tactic STRING,
    line INT64,
    goals_before INT64
);
CREATE REL TABLE OCCURS_IN(FROM TacticOccurrence TO Decl);
CREATE REL TABLE OF_KIND(FROM TacticOccurrence TO Tactic);

// v2 #135: per-target commentary metadata. Covers both v2-form commentary
// (external Lean idents — mathlib, Lean core, third-party) and any future
// internal-target form. The id is the resolved target name when concrete,
// otherwise the "kind/num" key as a fallback.
// `aliases` / `alias_refs` are comma-joined strings (Lean idents and
// `kind/num` respectively); kuzu DDL doesn't take the array shape we
// want, so split on `,` in the consumer.
// `suppressed` mirrors the decl's `suppress` field — viewer hides by
// default but the node is still indexed for queries.
CREATE NODE TABLE Commentary(
    id STRING PRIMARY KEY,
    target_kind STRING,
    target_num STRING,
    external_target STRING,
    decl STRING,
    page STRING,
    page_end STRING,
    display_name STRING,
    preface STRING,
    notes STRING,
    tags STRING,
    aliases STRING,
    alias_refs STRING,
    suppressed BOOLEAN
);

// Term-level dependency: a constant referenced inside another's value/proof.
CREATE REL TABLE USES(FROM Decl TO Decl);

// Declaration-to-module association.
CREATE REL TABLE DECLARED_IN(FROM Decl TO Module);

// Module-level import edge (distinct from term-level USES).
CREATE REL TABLE IMPORTS(FROM Module TO Module);

// Tactic occurrence inside a declaration's proof body.
// `count` aggregates multiple uses; `line` is the first occurrence.
CREATE REL TABLE USED_TACTIC(FROM Decl TO Tactic, line INT64, count INT64);

// v2 #135: commentary points at its target decl. For external commentary,
// the target Decl may not exist in our local environment — the edge is
// dropped if there's no matching Decl, but the Commentary node itself
// still carries the external_target string for downstream queries.
CREATE REL TABLE COMMENTS_ON(FROM Commentary TO Decl);

// v2 #135 follow-on: cross-references between tagged externals. When
// commentary T's external_target uses commentary U's external_target at
// the kernel level (Lean Expr.foldConsts), an edge T → U is created.
// This is what surfaces the "tag two things, the graph emerges"
// property — the atlas dump walks the kernel for every tagged decl
// and intersects referenced consts with the tagged set.
CREATE REL TABLE REFERENCES(FROM Commentary TO Commentary);

// v2 #139 (Phase 4 `alternate := by`): an alternate is a separate atlas
// node pointing back at the canonical `result` it re-proves. Edge
// direction matches semantics: alternate → canonical (alternate "is an
// alternate of" canonical). Populated by ingest.py from the dump's
// `alternate_of` field.
CREATE REL TABLE ALTERNATE_OF(FROM Commentary TO Commentary);

// v2 #141 (Phase 5) — natural theorem complexes. A complex is just a
// prefix of an atlas num: `1.2.B.a` is implicitly a member of
// complexes `1.2.B` (level 3), `1.2` (level 2), `1` (level 1). The
// frontend uses this to render progressively-coarser views of the
// theorem graph (the Vakil "chapter dependency graph" sits at level 1).
//
// `name` is the prefix string (e.g. "1.2.B"); `level` is the segment
// count (the number of dots + 1). Complex nodes are created by
// ingest.py from each decl's `complex_path` field.
CREATE NODE TABLE Complex(
    name STRING PRIMARY KEY,
    level INT64
);

// Each Commentary belongs to its prefix complexes. A decl with num
// `1.2.B.a` has 3 MEMBER_OF edges: → 1.2.B, → 1.2, → 1.
CREATE REL TABLE MEMBER_OF(FROM Commentary TO Complex);

// Parent-child within the complex hierarchy: `1.2` CONTAINS `1.2.B`
// CONTAINS `1.2.B.a`. Lets the frontend traverse the tree without
// having to re-split strings.
CREATE REL TABLE CONTAINS(FROM Complex TO Complex);
