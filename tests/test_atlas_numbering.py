"""Tests for `atlas_api.numbering` — atlas-number sort key.

Same algorithm as `cartograph/src/lib/atlas/number.ts` (which we deleted
once the server became authoritative). The TypeScript test suite is the
load-bearing companion to this one; if behavior here drifts, the
cartograph end-to-end TOC ordering breaks.
"""

from __future__ import annotations

import pytest
from hypothesis import given, strategies as st

from atlas_api.numbering import (
    atlas_sort_key,
    parse_atlas_number,
    parse_atlas_segment,
)


# ---------- parse_atlas_segment ----------


@pytest.mark.parametrize(
    "inp,expected",
    [
        ("0", (0, "")),
        ("1", (1, "")),
        ("10", (10, "")),
        ("", (0, "")),
        ("a", (0, "a")),
        ("alt-flat", (0, "alt-flat")),
        ("alt1", (0, "alt1")),
        ("3rd", (3, "rd")),
        ("5xyz", (5, "xyz")),
    ],
)
def test_parse_segment(inp: str, expected: tuple[int, str]) -> None:
    assert parse_atlas_segment(inp) == expected


@given(st.text(min_size=0, max_size=16))
def test_parse_segment_returns_nonneg_int(s: str) -> None:
    n, _ = parse_atlas_segment(s)
    assert n >= 0


@given(
    st.integers(min_value=0, max_value=999_999),
    st.from_regex(r"^[A-Za-z\-_][A-Za-z0-9\-_]*$|^$", fullmatch=True),
)
def test_parse_segment_round_trip(n: int, suffix: str) -> None:
    s = f"{n}{suffix}"
    parsed_n, parsed_suffix = parse_atlas_segment(s)
    assert parsed_n == n
    assert parsed_suffix == suffix


# ---------- parse_atlas_number ----------


def test_parse_number_splits_and_parses() -> None:
    assert parse_atlas_number("5.3.a") == [(5, ""), (3, ""), (0, "a")]


def test_parse_number_single_segment() -> None:
    assert parse_atlas_number("17") == [(17, "")]


def test_parse_number_trailing_dot() -> None:
    assert parse_atlas_number("5.") == [(5, ""), (0, "")]


# ---------- atlas_sort_key (the public surface) ----------


_LOAD_BEARING_ORDERINGS = [
    # Numeric beats lexical: "10" must outrank "3".
    ("5.3", "5.10"),
    ("1.1", "1.2"),
    ("1", "2"),
    # Shorter prefix sorts first.
    ("5.3", "5.3.a"),
    ("5.1", "5.1.alt-flat"),
    # Sibling alternates: distinct non-numeric suffixes must order.
    ("5.3.a", "5.3.b"),
    ("5.3.a", "5.3.a.alt1"),
    ("5.3.a.alt1", "5.3.a.alt2"),
    # Lexical < hyphenated.
    ("5.3.a", "5.3.alt-flat"),
    # Multi-result, alternates, suppressed all in one TOC.
    ("5.10", "5.11"),
]


@pytest.mark.parametrize("lo,hi", _LOAD_BEARING_ORDERINGS)
def test_load_bearing_ordering(lo: str, hi: str) -> None:
    assert atlas_sort_key(lo) < atlas_sort_key(hi)
    assert atlas_sort_key(hi) > atlas_sort_key(lo)


def test_identical_keys_compare_equal() -> None:
    for s in ("1", "1.2", "5.3.a", "5.3.a.alt1", "5.1.alt-flat"):
        assert atlas_sort_key(s) == atlas_sort_key(s)


def test_full_mereology_toc_sort() -> None:
    """The Mereology fixture's actual atlas numbers in canonical order."""
    inp = [
        "5.3.b",
        "5.10",
        "1.1",
        "5.3.a.alt2",
        "5.3.a",
        "5.3.a.alt1",
        "5.3.b.alt1",
        "5.1",
        "5.1.alt-flat",
        "5.3",
        "5.2",
        "2.2.i",
        "2.2.ii",
        "2.4",
    ]
    expected = [
        "1.1",
        "2.2.i",
        "2.2.ii",
        "2.4",
        "5.1",
        "5.1.alt-flat",
        "5.2",
        "5.3",
        "5.3.a",
        "5.3.a.alt1",
        "5.3.a.alt2",
        "5.3.b",
        "5.3.b.alt1",
        "5.10",
    ]
    assert sorted(inp, key=atlas_sort_key) == expected


# ----- properties -----

# An atlas number: 1-4 dotted segments, each either pure-int or int+suffix
# or pure-alpha. Mirrors the TS arbitrary in number.test.ts.
_segment = st.one_of(
    st.integers(min_value=0, max_value=99).map(str),
    st.tuples(
        st.integers(min_value=0, max_value=99),
        st.from_regex(r"^[A-Za-z][A-Za-z0-9\-]{0,5}$", fullmatch=True),
    ).map(lambda t: f"{t[0]}{t[1]}"),
    st.from_regex(r"^[A-Za-z][A-Za-z0-9\-]{0,5}$", fullmatch=True),
)
_atlas_num = st.lists(_segment, min_size=1, max_size=4).map(".".join)


@given(_atlas_num)
def test_property_reflexive(a: str) -> None:
    assert atlas_sort_key(a) == atlas_sort_key(a)


@given(_atlas_num, _atlas_num)
def test_property_antisymmetric(a: str, b: str) -> None:
    ka, kb = atlas_sort_key(a), atlas_sort_key(b)
    # Antisymmetric: if a < b then b > a, and vice versa.
    if ka < kb:
        assert kb > ka
    elif ka > kb:
        assert kb < ka
    else:
        assert ka == kb


@given(_atlas_num, _atlas_num, _atlas_num)
def test_property_transitive(a: str, b: str, c: str) -> None:
    ka, kb, kc = atlas_sort_key(a), atlas_sort_key(b), atlas_sort_key(c)
    if ka < kb and kb < kc:
        assert ka < kc
    if ka > kb and kb > kc:
        assert ka > kc
    if ka == kb and kb == kc:
        assert ka == kc


@given(st.lists(_atlas_num, min_size=0, max_size=20))
def test_property_sorted_is_monotone(xs: list[str]) -> None:
    sorted_xs = sorted(xs, key=atlas_sort_key)
    for i in range(1, len(sorted_xs)):
        assert atlas_sort_key(sorted_xs[i - 1]) <= atlas_sort_key(sorted_xs[i])
