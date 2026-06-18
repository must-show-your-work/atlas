/-
DumpV2.lean — atlas's own thin wrapper around `Atlas.Dump.dumpCommentary`.

Targets `AtlasTest` so this builds against atlas's smoke-test corpus.
Other consumer projects (high-tide, etc.) provide their own thin wrapper
that imports their library and calls the same dump function.

Run: `lake exe dumpv2`
-/

import Atlas
import AtlasTest

def main : IO Unit :=
  Atlas.Dump.dumpCommentary `AtlasTest
