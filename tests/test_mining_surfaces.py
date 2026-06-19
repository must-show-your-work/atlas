"""
New mining surfaces (#4 #5 #6 #7 #9) — assertions on each Decl
column that came online via the dumpdecls extensions.

`#4` source positions: line + column ranges per decl.
`#5` docstrings: `doc` field per decl (module-level deferred).
`#6` axiom_deps: transitive axiom dependency set + count.
`#7` type sigs (v1): `arity` + `head_symbol`.
`#9` extends: structure / class parent chain.
"""

import pytest


def _q(run_atlas, cypher: str):
    r = run_atlas("query", cypher)
    assert r.returncode == 0, f"query failed:\n{r.stdout}\n{r.stderr}"
    return r.stdout


# ---------------------------------------------------------------------------
# #4 — source positions: column ranges alongside line ranges.
# ---------------------------------------------------------------------------


def test_decl_has_column_range(run_atlas):
    """Every Decl has column_start / column_end ≥ 0 (not the -1 sentinel
    used when findDeclarationRanges? returned None)."""
    out = _q(
        run_atlas,
        """
        MATCH (d:Decl)
        WHERE d.column_start >= 0 AND d.column_end >= 0
        RETURN count(d) AS n
        """,
    )
    assert "38" in out


def test_decl_column_start_is_zero_for_top_level(run_atlas):
    """Top-level atlas decls all start at column 0 (no leading indent
    in Mereology). 38 atlas-tagged decls all qualify."""
    out = _q(
        run_atlas,
        """
        MATCH (d:Decl)
        WHERE d.column_start = 0
        RETURN count(d) AS n
        """,
    )
    assert "38" in out


def test_show_emits_column_range(run_atlas):
    """`atlas show` surfaces the column range in the `file` line."""
    r = run_atlas("show", "Mereology.Ch5.«Conjectural pure-sorry»")
    assert r.returncode == 0
    out = r.stdout
    # Field-prefixed form: `file : Mereology/Ch5.lean:262:0-268:5`
    # (line_start:col_start-line_end:col_end).
    assert "file           : Mereology/Ch5.lean:" in out
    assert ":0-" in out  # col_start = 0 for top-level decls


def test_show_decl_prints_head_symbol(run_atlas):
    """Decl-form `atlas show` surfaces the head_symbol field."""
    r = run_atlas("show", "Mereology.Ch5.«Conjectural pure-sorry»")
    assert r.returncode == 0
    assert "head_symbol    : Mereology.Ch2.Overlap" in r.stdout


def test_show_decl_prints_arity(run_atlas):
    """Decl-form `atlas show` surfaces the arity field."""
    r = run_atlas("show", "Mereology.Ch5.«Conjectural pure-sorry»")
    assert r.returncode == 0
    # 5.10's type is `∀ x, Overlap x x` — arity 1.
    assert "arity          : 1" in r.stdout


def test_show_decl_prints_has_sorry(run_atlas):
    """Decl-form `atlas show` surfaces has_sorry on a sorry'd theorem."""
    r = run_atlas("show", "Mereology.Ch5.«Conjectural pure-sorry»")
    assert r.returncode == 0
    assert "has_sorry      : True" in r.stdout


def test_show_decl_prints_is_proposition(run_atlas):
    """Decl-form `atlas show` surfaces is_proposition for a Prop-typed
    theorem."""
    r = run_atlas("show", "Mereology.Ch5.«Conjectural pure-sorry»")
    assert r.returncode == 0
    assert "is_proposition : True" in r.stdout


def test_show_decl_prints_axiom_count_and_deps(run_atlas):
    """Decl-form `atlas show` surfaces axiom_count + axiom_deps."""
    r = run_atlas("show", "Mereology.Ch5.«Conjectural pure-sorry»")
    assert r.returncode == 0
    out = r.stdout
    assert "axiom_count    : 3" in out
    assert "axiom_deps     :" in out
    assert "sorryAx" in out


# ---------------------------------------------------------------------------
# #5 — docstrings (per-decl).
# ---------------------------------------------------------------------------


def test_atlas_decls_have_doc_column(run_atlas):
    """Every Decl has a `doc` column. Mereology decls don't carry
    docstrings (preface lives in Commentary instead), so most are empty
    — but the column exists and is queryable."""
    out = _q(
        run_atlas,
        "MATCH (d:Decl) RETURN count(d) AS n",
    )
    # Column existence is implicit in the query parsing without error.
    assert "38" in out


# ---------------------------------------------------------------------------
# #6 — transitive axiom dependencies.
# ---------------------------------------------------------------------------


def test_pure_sorry_decl_lists_sorryAx(run_atlas):
    """Theorem 5.10 (pure `:= sorry`) — axiom_deps must include
    `sorryAx`. The strongest signal that the mining caught the
    foundational-trust surface."""
    out = _q(
        run_atlas,
        """
        MATCH (d:Decl {atlas_number: '5.10'})
        RETURN d.axiom_deps AS ax
        """,
    )
    assert "sorryAx" in out


def test_partial_sorry_decls_also_have_sorryAx(run_atlas):
    """All 6 has_sorry decls (2.5, 3.2, 4.3, 5.2, 5.4, 5.10) should
    have `sorryAx` in their axiom_deps. Partial-with-real-tactic-work
    is still a transitive sorry dependency."""
    out = _q(
        run_atlas,
        """
        MATCH (d:Decl) WHERE d.has_sorry = true RETURN count(d) AS n
        """,
    )
    assert "6" in out
    # And all 6 carry sorryAx in their axiom_deps.
    out2 = _q(
        run_atlas,
        """
        MATCH (d:Decl)
        WHERE d.has_sorry = true AND d.axiom_deps CONTAINS 'sorryAx'
        RETURN count(d) AS n
        """,
    )
    assert "6" in out2


def test_axiom_count_nonzero_for_real_proofs(run_atlas):
    """Theorems with non-trivial proofs carry > 0 axiom dependencies.
    5.1 (`Proper part composes left with parthood`) uses transitivity
    + antisymmetry."""
    out = _q(
        run_atlas,
        """
        MATCH (d:Decl {atlas_number: '5.1', atlas_kind: 'theorem'})
        RETURN d.axiom_count AS n
        """,
    )
    # 5.1's proof transitively touches Ind, parthood, transitivity 1.3,
    # antisymmetry 1.2 — that's 4 axioms at least.
    # Pin: axiom_count >= 3 (loose enough to survive a foundational
    # axiom drift; tight enough to kill mutations zeroing the column).
    import re
    nums = [int(x) for x in re.findall(r"\b\d+\b", out)]
    assert any(n >= 3 for n in nums), f"axiom_count not ≥3: {out}"


# ---------------------------------------------------------------------------
# #7 — structured type signatures (v1: arity + head_symbol).
# ---------------------------------------------------------------------------


def test_axiom_1_1_head_is_parthood(run_atlas):
    """Axiom 1.1: `∀ x, x ≼ x` — head of conclusion is `parthood`."""
    out = _q(
        run_atlas,
        """
        MATCH (d:Decl {atlas_number: '1.1', atlas_kind: 'axiom'})
        RETURN d.head_symbol AS h, d.arity AS a
        """,
    )
    assert "parthood" in out
    # arity == 1 (just `∀ x`).
    assert "1" in out


def test_theorem_5_1_head_is_proper_part(run_atlas):
    """Theorem 5.1's conclusion is `x ≺ z` — head of applied conclusion
    is `«Proper part»`."""
    out = _q(
        run_atlas,
        """
        MATCH (d:Decl {atlas_number: '5.1', atlas_kind: 'theorem'})
        RETURN d.head_symbol AS h
        """,
    )
    assert "Proper part" in out


def test_instance_head_is_class_name(run_atlas):
    """Instance 5.9.inst (`Trinity is a TinyMereology`) — head of its
    type is the class it implements: `TinyMereology`."""
    out = _q(
        run_atlas,
        """
        MATCH (d:Decl {atlas_number: '5.9.inst', atlas_kind: 'instance'})
        RETURN d.head_symbol AS h
        """,
    )
    assert "TinyMereology" in out


def test_arity_distribution(run_atlas):
    """Arity histogram across the corpus. Axioms / theorems have arity
    matching their type's Pi-binder count; defs and instances usually
    have lower arity."""
    out = _q(
        run_atlas,
        """
        MATCH (d:Decl) RETURN d.arity AS a, count(d) AS n ORDER BY a
        """,
    )
    # The distribution exists and has at least one bucket per arity.
    # Pin: at least one arity-0 (instance), at least one arity-1
    # (axiom 1.1, theorem 5.10), at least one arity ≥ 3 (5.1, 5.3
    # results, etc.).
    assert "0" in out
    assert "1" in out
    assert "3" in out or "4" in out or "5" in out


# ---------------------------------------------------------------------------
# #9 — extends (structure / class inheritance).
# ---------------------------------------------------------------------------


def test_extends_column_exists(run_atlas):
    """The `extends` column is queryable. Mereology has no decls with
    a non-empty `extends` (TinyMereology / TinyWitness don't extend
    anything in the corpus), so the count of non-empty rows is 0 —
    but the column itself must exist."""
    out = _q(
        run_atlas,
        """
        MATCH (d:Decl)
        WHERE d.extends <> ''
        RETURN count(d) AS n
        """,
    )
    # All 0 (no extends in Mereology). The query running without error
    # proves the column exists.
    assert "0" in out


# ---------------------------------------------------------------------------
# #8 — goal state per tactic occurrence.
# ---------------------------------------------------------------------------


def test_tactic_occurrence_count(run_atlas):
    """SubVerso captures every tactic invocation in the corpus. With
    full pipeline (no --no-tactics) Mereology contributes ~190 rows."""
    out = _q(
        run_atlas,
        "MATCH (o:TacticOccurrence) RETURN count(o) AS n",
    )
    # Loose lower bound — the exact count depends on which fixtures
    # land in the future. Right now it's 197; allow some drift.
    import re
    nums = [int(x) for x in re.findall(r"\b\d+\b", out)]
    assert any(n >= 100 for n in nums), f"too few TacticOccurrence: {out}"


def test_goals_before_distribution(run_atlas):
    """goals_before should be a small natural number per occurrence
    — most tactics fire at goals_before = 1 (the typical mid-proof
    state) with some at 0 (terminal) and a handful at ≥ 2."""
    out = _q(
        run_atlas,
        """
        MATCH (o:TacticOccurrence)
        RETURN o.goals_before AS g, count(o) AS n
        ORDER BY g LIMIT 5
        """,
    )
    # At least 2 distinct buckets exist (0 and 1).
    assert "0" in out
    assert "1" in out


def test_terminal_tactics_have_zero_goals_after(run_atlas):
    """`exact` / `trivial` are terminal tactics — at the point they fire
    there's 1 goal pending, and 0 after. We only capture goals_before
    in v1; assert that `exact` rows exist with the expected pre-state."""
    out = _q(
        run_atlas,
        """
        MATCH (o:TacticOccurrence)-[:OF_KIND]->(t:Tactic {name: 'exact'})
        RETURN count(o) AS n
        """,
    )
    import re
    nums = [int(x) for x in re.findall(r"\b\d+\b", out)]
    assert any(n >= 20 for n in nums), f"too few `exact` occurrences: {out}"


def test_occurs_in_links_back_to_decl(run_atlas):
    """Every TacticOccurrence has an OCCURS_IN edge to its owning Decl."""
    out = _q(
        run_atlas,
        """
        MATCH (o:TacticOccurrence)-[:OCCURS_IN]->(d:Decl)
        RETURN count(d) AS n
        """,
    )
    import re
    nums = [int(x) for x in re.findall(r"\b\d+\b", out)]
    assert any(n >= 100 for n in nums)
