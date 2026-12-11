# Ported from R3V internal/textmerge (textmerge_test.go, twice_test.go).
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from abletoncommit.merge.textmerge import Hunk, Side, hunks, merge


@pytest.mark.parametrize("name,base,ours,theirs,want,clean", [
    ("both add elsewhere", "a\nb\nc\n", "x\na\nb\nc\n", "a\nb\nc\ny\n", "x\na\nb\nc\ny\n", True),
    ("edit different lines", "a\nb\nc\nd\n", "A\nb\nc\nd\n", "a\nb\nc\nD\n", "A\nb\nc\nD\n", True),
    ("same edit both sides", "a\nb\n", "a\nB\n", "a\nB\n", "a\nB\n", True),
    ("one side deletes", "a\nb\nc\n", "a\nc\n", "a\nb\nc\nd\n", "a\nc\nd\n", True),
    ("only theirs", "a\n", "a\n", "a\nb\n", "a\nb\n", True),
    ("no final newline", "a\nb", "a\nB", "z\na\nb", "z\na\nB", True),
    ("from empty, same text", "", "a\n", "a\n", "a\n", True),
    ("same line differently", "a\nb\nc\n", "a\nX\nc\n", "a\nY\nc\n", "", False),
    ("both insert at same place", "a\nc\n", "a\nb1\nc\n", "a\nb2\nc\n", "", False),
])
def test_merge(name, base, ours, theirs, want, clean):
    got, ok = merge(base.encode(), ours.encode(), theirs.encode())
    assert ok == clean
    if clean:
        assert got == want.encode()


@pytest.mark.parametrize("name,base,ours,theirs,want_hunks,choices,want", [
    ("adjacent edits", "a\nb\nc\n", "A\nb\nc\n", "a\nB\nc\n",
     [Hunk(Side(1, 2, "a\nb\n"), Side(1, 2, "A\nb\n"), Side(1, 2, "a\nB\n"))], ["ours"], "A\nb\nc\n"),
    ("insert at same place", "a\nc\n", "a\nb1\nc\n", "a\nb2\nc\n",
     [Hunk(Side(2, 0, ""), Side(2, 1, "b1\n"), Side(2, 1, "b2\n"))], ["both"], "a\nb1\nb2\nc\n"),
    ("delete vs change", "a\nb\nc\n", "a\nc\n", "a\nB\nc\n",
     [Hunk(Side(2, 1, "b\n"), Side(2, 0, ""), Side(2, 1, "B\n"))], ["theirs"], "a\nB\nc\n"),
    ("crlf", "a\r\nb\r\nc\r\n", "a\r\nX\r\nc\r\n", "a\r\nY\r\nc\r\n",
     [Hunk(Side(2, 1, "b\r\n"), Side(2, 1, "X\r\n"), Side(2, 1, "Y\r\n"))], ["both"], "a\r\nX\r\nY\r\nc\r\n"),
    ("no trailing newline", "a\nb", "a\nX", "a\nY",
     [Hunk(Side(2, 1, "b"), Side(2, 1, "X"), Side(2, 1, "Y"))], ["both"], "a\nX\nY"),
    ("crlf, no trailing newline", "a\r\nb", "a\r\nX", "a\r\nY",
     [Hunk(Side(2, 1, "b"), Side(2, 1, "X"), Side(2, 1, "Y"))], ["both"], "a\r\nX\r\nY"),
    ("two hunks, a clean change between", "1\n2\n3\n4\n5\n6\n7\n", "1\nO2\n3\n4\n5\nO6\n7\n",
     "1\nT2\n3\nT4\n5\nT6\n7\n",
     [Hunk(Side(2, 1, "2\n"), Side(2, 1, "O2\n"), Side(2, 1, "T2\n")),
      Hunk(Side(6, 1, "6\n"), Side(6, 1, "O6\n"), Side(6, 1, "T6\n"))],
     ["ours", "theirs"], "1\nO2\n3\nT4\n5\nT6\n7\n"),
    ("clean", "a\nb\nc\n", "A\nb\nc\n", "a\nb\nC\n", [], None, "A\nb\nC\n"),
])
def test_hunks(name, base, ours, theirs, want_hunks, choices, want):
    res = hunks(base.encode(), ours.encode(), theirs.encode())
    assert res.hunks() == want_hunks
    assert res.resolve(choices) == want.encode()
    if want_hunks:
        with pytest.raises(ValueError):
            res.resolve(None)
        with pytest.raises(ValueError):
            res.resolve(["mine"] * len(want_hunks))


def test_added_on_both_sides():
    """Both sides add the same function, in different places: merged it
    would be there twice, so each place is a hunk to decide. The same
    addition in the same place is taken once; a few short lines alike
    (braces) are no matter."""
    base = "import x\n\nfunction a() {}\n\nfunction z() {}\n"
    fn = "function b() {\n  const v = 2\n  return v\n}\n\n"
    ours = base.replace("function a()", fn + "function a()", 1)
    theirs = base.replace("function z()", fn + "function z()", 1)
    res = hunks(base.encode(), ours.encode(), theirs.encode())
    assert len(res.hunks()) == 2
    merged = res.resolve(["ours", "ours"]).decode()
    assert merged.count("function b()") == 1 and merged.startswith("import x\n\nfunction b()")
    merged, clean = merge(base.encode(), ours.encode(), ours.encode())
    assert clean and merged.decode().count("function b()") == 1
    o = base.replace("function a() {}", "function a() {\n}", 1)
    th = base.replace("function z() {}", "function z() {\n}", 1)
    merged, clean = merge(base.encode(), o.encode(), th.encode())
    assert clean and "a() {\n}" in merged.decode() and "z() {\n}" in merged.decode()


def test_bytes_that_are_not_utf8_survive():
    base = b"a\n\xff\xfe\nc\n"
    merged, clean = merge(base, base.replace(b"a", b"A"), base.replace(b"c", b"C"))
    assert clean and merged == b"A\n\xff\xfe\nC\n"


lines = st.lists(st.sampled_from(["a\n", "b\n", "c\n", "d\n", "x\n"]), max_size=12).map("".join)


@settings(max_examples=300, deadline=None)
@given(lines, lines)
def test_one_side_changed_takes_it(base, changed):
    for ours, theirs in ((base, changed), (changed, base)):
        merged, clean = merge(base.encode(), ours.encode(), theirs.encode())
        assert clean and merged == changed.encode()


@settings(max_examples=300, deadline=None)
@given(lines, lines, lines)
def test_resolving_every_hunk_ours_or_theirs(base, ours, theirs):
    res = hunks(base.encode(), ours.encode(), theirs.encode())
    n = len(res.hunks())
    res.resolve(["ours"] * n)
    res.resolve(["theirs"] * n)
    res.resolve(["both"] * n)
