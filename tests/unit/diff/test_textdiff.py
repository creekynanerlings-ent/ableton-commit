# Ported from R3V internal/textdiff/textdiff_test.go.
import random

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from abletoncommit.diff import textdiff
from abletoncommit.diff.textdiff import diff, hunks, split


def check(a, b, ops) -> int:
    """ops walk both a and b completely, in order, keeping only equal lines;
    returns how many lines changed."""
    i = j = edits = 0
    for op in ops:
        if op.kind == "=":
            assert op.a == i and op.b == j and a[i] == b[j], f"bad keep {op} at {i},{j}"
            i, j = i + 1, j + 1
        elif op.kind == "-":
            assert op.a == i, f"bad remove {op} at {i}"
            i, edits = i + 1, edits + 1
        else:
            assert op.b == j, f"bad add {op} at {j}"
            j, edits = j + 1, edits + 1
    assert (i, j) == (len(a), len(b))
    return edits


def lcs(a, b) -> int:
    dp = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) - 1, -1, -1):
        for j in range(len(b) - 1, -1, -1):
            dp[i][j] = dp[i + 1][j + 1] + 1 if a[i] == b[j] else max(dp[i + 1][j], dp[i][j + 1])
    return dp[0][0]


def test_diff_shortest():
    rng = random.Random(1)
    words = ["a", "b", "c", "d"]

    def gen():
        return [rng.choice(words) for _ in range(rng.randrange(25))]

    for _ in range(3000):
        a, b = gen(), gen()
        assert check(a, b, diff(a, b)) == len(a) + len(b) - 2 * lcs(a, b), f"{a} -> {b}"


@settings(max_examples=300, deadline=None)
@given(st.lists(st.sampled_from("abc"), max_size=30), st.lists(st.sampled_from("abc"), max_size=30))
def test_diff_shortest_property(a, b):
    assert check(a, b, diff(a, b)) == len(a) + len(b) - 2 * lcs(a, b)


def test_diff_too_many_edits(monkeypatch):
    monkeypatch.setattr(textdiff, "MAX_EDITS", 3)
    a = "x 1 2 3 4 5 y".split(" ")
    b = "x 6 7 8 9 y".split(" ")
    ops = diff(a, b)
    check(a, b, ops)
    assert ops[0].kind == "=" and ops[-1].kind == "=" and ops[1].kind == "-" and ops[6].kind == "+"


@pytest.mark.parametrize("text,want", [("", []), ("a", ["a"]), ("a\n", ["a"]), ("a\r\nb\r\n", ["a", "b"]),
                                       ("a\n\nb", ["a", "", "b"])])
def test_split(text, want):
    assert split(text) == want


def test_hunks():
    a = [chr(ord("A") + i % 26) for i in range(1, 31)]
    b = list(a)
    b[4] = "changed"  # line 5
    b = b[:20] + ["new"] + b[20:]  # after line 20
    hs = hunks(a, b, 3)
    assert len(hs) == 2
    first = hs[0].lines
    assert first[0].old == 2 and first[-1].old == 8
    assert " ".join(l.kind for l in first) == "same same same del add same same same"
    l = hs[1].lines[3]
    assert (l.kind, l.new, l.text) == ("add", 21, "new")
    # Changes 6 lines apart share a hunk.
    c = list(a)
    c[4], c[10] = "x", "y"
    assert len(hunks(a, c, 3)) == 1
    assert hunks(a, a, 3) == []
    assert hs[1].to_json()["lines"][3] == {"kind": "add", "old": 0, "new": 21, "text": "new"}
