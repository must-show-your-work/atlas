"""Atlas-number ordering.

Atlas numbers are dotted, mixed-numeric/alphabetic strings like ``"1.2"``,
``"5.3.a"``, ``"5.3.a.alt1"``, ``"5.10"``. Plain lexicographic ordering
sorts ``"5.10"`` before ``"5.3"`` (wrong) and collapses sibling alternates.

Each dotted segment parses as a ``(numeric_prefix, alphanumeric_suffix)``
tuple:

  ``"10"``     -> ``(10, "")``
  ``"a"``      -> ``(0,  "a")``
  ``"alt1"``   -> ``(0,  "alt1")``
  ``"3rd"``    -> ``(3,  "rd")``

Tuples compare lexicographically: numeric prefix first (so ``"5.10"``
sorts after ``"5.3"``), then suffix lexically (so ``"5.3.a"`` sorts
before ``"5.3.b"``). Across differing lengths, the shorter wins on equal
prefixes - so ``"5.3"`` sorts before ``"5.3.a"`` and ``"5.1"`` before
``"5.1.alt-flat"``.

This is the canonical ordering shared by every atlas consumer; the
TypeScript port in ``cartograph/src/lib/atlas/number.ts`` was
intentionally retired in favour of trusting the server's sort.
"""

from __future__ import annotations

# A parsed segment: (numeric_prefix, alphanumeric_suffix).
AtlasSegment = tuple[int, str]


def parse_atlas_segment(s: str) -> AtlasSegment:
    """Parse one dotted segment into ``(numeric_prefix, suffix)``."""
    i = 0
    for ch in s:
        if not ("0" <= ch <= "9"):
            break
        i += 1
    num_str = s[:i]
    rest = s[i:]
    return (int(num_str) if num_str else 0, rest)


def parse_atlas_number(n: str) -> list[AtlasSegment]:
    """Parse a dotted atlas number into its segments."""
    return [parse_atlas_segment(p) for p in n.split(".")]


def atlas_sort_key(n: str) -> tuple[AtlasSegment, ...]:
    """Sort key for atlas numbers; usable with ``sorted(..., key=...)``."""
    return tuple(parse_atlas_number(n))
