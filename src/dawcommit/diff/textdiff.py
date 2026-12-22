"""Compares text line by line (Myers' diff): which lines stayed, which were
removed and which were added, and those changes in hunks with a few lines
around them, as a diff viewer shows them.

Ported from R3V internal/textdiff/textdiff.go.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import NamedTuple

# Bounds the work for one comparison. Beyond it the changed middle of the
# files is reported as all removed, then all added: still a correct diff,
# only a coarse one.
MAX_EDITS = 4000


class Op(NamedTuple):
    """One step from a to b."""

    kind: str  # "=" kept, "-" removed from a, "+" added from b
    a: int  # line in a ("=" and "-"); -1 otherwise
    b: int  # line in b ("=" and "+"); -1 otherwise


def diff(a: list[str], b: list[str]) -> list[Op]:
    """The steps that turn a into b, in order."""
    # Lines as numbers: comparing them is then cheap.
    ids: dict[str, int] = {}
    na = [ids.setdefault(x, len(ids)) for x in a]
    nb = [ids.setdefault(x, len(ids)) for x in b]

    # The same lines at the start and at the end need no search.
    pre = 0
    while pre < len(na) and pre < len(nb) and na[pre] == nb[pre]:
        pre += 1
    suf = 0
    while suf < len(na) - pre and suf < len(nb) - pre and na[len(na) - 1 - suf] == nb[len(nb) - 1 - suf]:
        suf += 1
    ops = [Op("=", i, i) for i in range(pre)]
    ma, mb = na[pre : len(na) - suf], nb[pre : len(nb) - suf]
    kinds = _myers(ma, mb)
    if kinds is not None:
        i = j = pre
        for k in kinds:
            if k == "=":
                ops.append(Op("=", i, j))
                i, j = i + 1, j + 1
            elif k == "-":
                ops.append(Op("-", i, -1))
                i += 1
            else:
                ops.append(Op("+", -1, j))
                j += 1
    else:
        ops += [Op("-", pre + i, -1) for i in range(len(ma))]
        ops += [Op("+", -1, pre + j) for j in range(len(mb))]
    ops += [Op("=", len(a) - suf + i, len(b) - suf + i) for i in range(suf)]
    return ops


def _myers(a: list[int], b: list[int]) -> list[str] | None:
    """A shortest edit script from a to b ("=", "-", "+" per step), or None
    when it takes more than MAX_EDITS removals and additions."""
    n, m = len(a), len(b)
    limit = min(n + m, MAX_EDITS)
    off = limit + 1  # v is indexed by k + off (k runs from -d to d)
    v = [0] * (2 * limit + 3)  # furthest x on each diagonal k = x - y
    trace: list[list[int]] = []  # trace[d]: v[-d-1 .. d+1] as it was before step d
    # d: the number of removals and additions so far; each step extends every
    # diagonal reachable with d of them as far as it goes.
    for d in range(limit + 1):
        trace.append(v[off - d - 1 : off + d + 2])
        for k in range(-d, d + 1, 2):
            if k == -d or (k != d and v[off + k - 1] < v[off + k + 1]):
                x = v[off + k + 1]  # down: a line added
            else:
                x = v[off + k - 1] + 1  # right: a line removed
            y = x - k
            while x < n and y < m and a[x] == b[y]:  # a "snake": equal lines are free
                x, y = x + 1, y + 1
            v[off + k] = x
            if x >= n and y >= m:  # both ends reached: d is the shortest edit
                return _backtrack(trace, n, m)
    return None


def _backtrack(trace: list[list[int]], n: int, m: int) -> list[str]:
    """Walks a Myers diff's trace back from the end into the edit script.

    Args:
        trace: The furthest x on each diagonal, after each step.
        n: How many lines the old text has.
        m: How many lines the new text has.

    Returns:
        One step per line, in order: ``=`` kept, ``-`` removed, ``+`` added.
    """
    out: list[str] = []
    x, y = n, m
    # From the end back to the start: at each step find the diagonal the path
    # came from, take the equal lines (snake) back to it, then the one edit.
    for d in range(len(trace) - 1, -1, -1):
        v = trace[d]

        def at(k: int, v: list[int] = v, d: int = d) -> int:  # v as it was before step d (trace keeps v[-d-1 .. d+1])
            return v[k + d + 1]

        k = x - y
        pk = k + 1 if k == -d or (k != d and at(k - 1) < at(k + 1)) else k - 1  # the same choice _myers made going forward
        px = at(pk)
        py = px - pk
        while x > px and y > py:
            out.append("=")
            x, y = x - 1, y - 1
        if d > 0:
            if x == px:
                out.append("+")
                y -= 1
            else:
                out.append("-")
                x -= 1
        x, y = px, py
    out.reverse()  # collected end first
    return out


def split(text: str) -> list[str]:
    """Cuts text into lines without their line endings."""
    if text == "":
        return []
    return [l.removesuffix("\r") for l in text.removesuffix("\n").split("\n")]


@dataclass
class Line:
    """One line of a hunk. old and new count from 1 (0: not on that side)."""

    kind: str  # same | add | del
    old: int
    new: int
    text: str

    def to_json(self) -> dict:
        """The line as JSON, as the app reads it."""
        return {"kind": self.kind, "old": self.old, "new": self.new, "text": self.text}


@dataclass
class Hunk:
    """A run of changes with up to context unchanged lines around it."""

    lines: list[Line] = field(default_factory=list)

    def to_json(self) -> dict:
        """The hunk as JSON, as the app reads it."""
        return {"lines": [l.to_json() for l in self.lines]}


def hunks(a: list[str], b: list[str], context: int) -> list[Hunk]:
    """Groups the changes from a to b; changes closer than 2*context lines
    share a hunk."""
    ops = diff(a, b)
    out = []
    i = 0
    while i < len(ops):
        if ops[i].kind == "=":
            i += 1
            continue
        start = max(i - context, 0)
        # Extend while the next change is close enough.
        end = i
        while end < len(ops):
            if ops[end].kind != "=":
                end += 1
                continue
            run = end
            while run < len(ops) and ops[run].kind == "=":
                run += 1
            if run == len(ops) or run - end > 2 * context:
                end = min(end + context, len(ops))
                break
            end = run
        h = Hunk()
        for op in ops[start:end]:
            if op.kind == "=":
                h.lines.append(Line("same", op.a + 1, op.b + 1, b[op.b]))
            elif op.kind == "-":
                h.lines.append(Line("del", op.a + 1, 0, a[op.a]))
            else:
                h.lines.append(Line("add", 0, op.b + 1, b[op.b]))
        out.append(h)
        i = end
    return out
