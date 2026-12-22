"""Merges text files line by line (a three-way merge, like diff3): changes
made on one side are taken; where both sides changed the same lines
differently, the merge isn't clean.

Ported from R3V internal/textmerge/textmerge.go. Files are bytes; they are
read as UTF-8 with undecodable bytes kept (surrogateescape), so any file
comes back byte for byte.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..diff import textdiff
from ..goconv import trim_space

# An addition found on both sides counts from this many lines that aren't
# blank (a closing brace on both isn't one).
MIN_TWICE = 3


@dataclass(frozen=True)
class Side:
    """A hunk's lines on one side: start is the first line's number (from
    1); with no lines (count 0), where they would be (before start)."""

    start: int
    count: int
    text: str

    def to_json(self) -> dict:
        """The side as JSON, as the app reads it."""
        return {"start": self.start, "count": self.count, "text": self.text}


@dataclass(frozen=True)
class Hunk:
    """One place both sides changed differently."""

    base: Side
    ours: Side
    theirs: Side


class Result:
    """A merge as parts in file order: the text merged on its own, and the
    hunks between it that need a choice, so one can be finished hunk by
    hunk."""

    def __init__(self, eol: str) -> None:
        self.parts: list[str | Hunk] = []
        self.eol = eol  # the files' line ending

    def hunks(self) -> list[Hunk]:
        """The places that need a choice, in file order."""
        return [p for p in self.parts if isinstance(p, Hunk)]

    def resolve(self, choices: list[str] | None) -> bytes:
        """The merged text with a choice for each hunk, in order: ours, theirs
        or both (ours then theirs)."""
        choices = choices or []
        out: list[str] = []
        n = 0
        for p in self.parts:
            if not isinstance(p, Hunk):
                out.append(p)
                continue
            if n >= len(choices):
                raise ValueError(f"hunk {n + 1} has no choice")
            c = choices[n]
            if c == "ours":
                out.append(p.ours.text)
            elif c == "theirs":
                out.append(p.theirs.text)
            elif c == "both":
                out.append(p.ours.text)
                # Ours ending the file without a newline would run into theirs.
                if p.ours.text and p.theirs.text and not p.ours.text.endswith("\n"):
                    out.append(self.eol)
                out.append(p.theirs.text)
            else:
                raise ValueError(f"hunk {n + 1}: unknown choice {c!r}")
            n += 1
        return _encode("".join(out))


def merge(base: bytes, ours: bytes, theirs: bytes) -> tuple[bytes | None, bool]:
    """Merges ours and theirs, both changed from base. clean is False when
    the changes touch the same lines differently."""
    res = hunks(base, ours, theirs)
    if res.hunks():
        return None, False
    return res.resolve(None), True


def _decode(b: bytes) -> str:
    """Bytes as text (bytes that aren't UTF-8 kept as surrogates)."""
    return b.decode("utf-8", "surrogateescape")


def _encode(s: str) -> bytes:
    """Text back as bytes (surrogates back as the bytes they stood for)."""
    return s.encode("utf-8", "surrogateescape")


def hunks(base: bytes, ours: bytes, theirs: bytes) -> Result:
    """Merges ours and theirs, both changed from base, keeping each place
    that collides as a hunk. A change one side made that adds what the other
    side added somewhere else (a function both wrote, in two places) is a
    hunk too: merged, it would be there twice."""
    b, o, t = _lines(base), _lines(ours), _lines(theirs)
    mo, mt = _match(b, o), _match(b, t)  # for each base line, where it is in ours and in theirs (-1: gone)
    res = Result(eol=_newline(ours, theirs, base))
    chunks: list[tuple[int, int, int, list[str], list[str], list[str], bool]] = []  # (i, j, k, bc, oc, tc, same)
    i = j = k = 0  # where we are in base, ours and theirs
    while i < len(b) or j < len(o) or k < len(t):
        # The same base line on both sides, where both are now: unchanged.
        if i < len(b) and mo[i] == j and mt[i] == k:
            chunks.append((i, j, k, b[i : i + 1], [], [], True))
            i, j, k = i + 1, j + 1, k + 1
            continue
        # The next base line both sides still have ends this chunk.
        i2, j2, k2 = len(b), len(o), len(t)
        for x in range(i, len(b)):
            if mo[x] >= j and mt[x] >= k:
                i2, j2, k2 = x, mo[x], mt[x]
                break
        chunks.append((i, j, k, b[i:i2], o[j:j2], t[k:k2], False))
        i, j, k = i2, j2, k2

    # What each side added where only it changed things.
    ours_added, theirs_added = [], []
    for _, _, _, bc, oc, tc, same in chunks:
        if same:
            continue
        if tc == bc and oc != bc:
            ours_added.append(_added(oc))
        elif oc == bc and tc != bc:
            theirs_added.append(_added(tc))

    # Whether a side's addition (of MIN_TWICE lines or more) is in, or holds, one
    # the other side made elsewhere.
    def twice(mine: str, others: list[str]) -> bool:
        if mine.count("\n") < MIN_TWICE:
            return False
        return any(mine in x or (x.count("\n") >= MIN_TWICE and x in mine) for x in others)

    clean: list[str] = []  # merged text since the last hunk

    def flush() -> None:
        if clean:
            res.parts.append("".join(clean))
            clean.clear()

    for ci, cj, ck, bc, oc, tc, same in chunks:
        if same:
            clean.append(bc[0])
        elif oc == bc and not twice(_added(tc), ours_added):  # only theirs changed it
            clean.append("".join(tc))
        elif oc == tc or (tc == bc and not twice(_added(oc), theirs_added)):  # both made the same change, or only ours changed it
            clean.append("".join(oc))
        else:
            flush()
            res.parts.append(Hunk(_side(bc, ci), _side(oc, cj), _side(tc, ck)))
    flush()
    return res


def _added(ls: list[str]) -> str:
    """A side's lines, blank ones and indentation left out: what it adds, to
    find on the other side."""
    return "".join(trim_space(l) + "\n" for l in ls if trim_space(l))


def _side(ls: list[str], at: int) -> Side:
    """One side of a conflict hunk.

    Args:
        ls: Its lines.
        at: Where they start (0-based).

    Returns:
        The side: its first line (1-based), how many lines, and their text.
    """
    n = len(ls)
    if n > 0 and ls[-1] == "":  # (what follows a file's last newline)
        n -= 1
    return Side(start=at + 1, count=n, text="".join(ls))


def _newline(*files: bytes) -> str:
    """The line ending the files use: their first line's."""
    for f in files:
        i = f.find(b"\n")
        if i >= 0:
            return "\r\n" if i > 0 and f[i - 1 : i] == b"\r" else "\n"
    return "\n"


def _lines(data: bytes) -> list[str]:
    """strings.SplitAfter(data, "\\n"): a trailing "" after a final newline."""
    if not data:
        return []
    parts = _decode(data).split("\n")
    return [p + "\n" for p in parts[:-1]] + [parts[-1]]


def _match(a: list[str], b: list[str]) -> list[int]:
    """Each line of a's line in b along a shortest diff (-1 when unmatched)."""
    out = [-1] * len(a)
    for op in textdiff.diff(a, b):
        if op.kind == "=":
            out[op.a] = op.b
    return out
