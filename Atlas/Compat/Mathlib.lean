/-
Atlas/Compat/Mathlib.lean — opt-in compatibility with the
Batteries / Mathlib linter stack.

Three relevant tactic linters:

| Linter                                         | Where defined        | Public ignore API? |
|------------------------------------------------|----------------------|--------------------|
| `linter.extra.unreachableTactic` (Lean core)   | Lean stdlib          | Yes — handled in   |
|                                                |                      | `Atlas/Decl.lean`  |
| `linter.unreachableTactic` (Batteries)         | Batteries            | Yes — handled here |
| `linter.unusedTactic` (Mathlib)                | Mathlib              | Handled in `Atlas/Decl.lean` via fake-TacticInfo push (#147) |

Usage from a consumer:

  import Atlas
  import Atlas.Compat.Mathlib

`Atlas/Decl.lean` registers our atlas decl kinds with Lean core's
ignore set unconditionally, so the Lean-core linter is always
quiet. This file adds the same registration for Batteries.
Mathlib's `linter.unusedTactic` is silenced by the fake-TacticInfo
push in `processClaimsTactics` — see #147 for the design.
-/

import Atlas.Decl
import Batteries.Linter.UnreachableTactic

initialize
  Batteries.Linter.UnreachableTactic.addIgnoreTacticKind `Atlas.atlasDecl
  Batteries.Linter.UnreachableTactic.addIgnoreTacticKind `Atlas.atlasAxiomDecl
  Batteries.Linter.UnreachableTactic.addIgnoreTacticKind `Atlas.atlasWhereDecl
  Batteries.Linter.UnreachableTactic.addIgnoreTacticKind `Atlas.atlasInductiveDecl
