/-
Atlas/Compat/Mathlib.lean — opt-in compatibility with the
Batteries / Mathlib linter stack.

Three relevant tactic linters:

| Linter                                         | Where defined        | Public ignore API? |
|------------------------------------------------|----------------------|--------------------|
| `linter.extra.unreachableTactic` (Lean core)   | Lean stdlib          | Yes — handled in   |
|                                                |                      | `Atlas/Decl.lean`  |
| `linter.unreachableTactic` (Batteries)         | Batteries            | Yes — handled here |
| `linter.unusedTactic` (Mathlib)                | Mathlib              | No (module-private)|

Consumers using Mathlib's `linter.unusedTactic` still need:

  set_option linter.unusedTactic false

at the top of any file with Phase 3 `result`-block decls, until
Mathlib exposes its `addIgnoreTacticKind` (or we add a fake-TacticInfo
push from the atlas decl elab to satisfy the eraser).

Usage from a consumer:

  import Atlas
  import Atlas.Compat.Mathlib

`Atlas/Decl.lean` registers our atlas decl kinds with Lean core's
ignore set unconditionally, so the Lean-core linter is always
quiet. This file adds the same registration for Batteries.
-/

import Atlas.Decl
import Batteries.Linter.UnreachableTactic

initialize
  Batteries.Linter.UnreachableTactic.addIgnoreTacticKind `Atlas.atlasDecl
  Batteries.Linter.UnreachableTactic.addIgnoreTacticKind `Atlas.atlasAxiomDecl
  Batteries.Linter.UnreachableTactic.addIgnoreTacticKind `Atlas.atlasWhereDecl
  Batteries.Linter.UnreachableTactic.addIgnoreTacticKind `Atlas.atlasInductiveDecl
