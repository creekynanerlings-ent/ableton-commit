"""The history: versions newest first, ancestors, the main line.

Ported from R3V internal/project (the history part of sync.go).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..store.manifest import Manifest
from .repo import R3VError

if TYPE_CHECKING:  # (each mixin's self: the Repo they make up, __init__.py)
    from . import Repo


class LogMixin:
    # --- history ---

    """The Repo's history walks: ancestors, the log, and merge bases."""
    def ancestors(self: Repo, id: str) -> set[str]:
        """id and every version reachable through parents."""
        seen: set[str] = set()
        stack = [id]
        while stack:
            cur = stack.pop()
            if not cur or cur in seen:
                continue
            seen.add(cur)
            stack += self.header(cur).parents or []
        return seen

    def is_ancestor(self: Repo, a: str, b: str) -> bool:
        """Whether version a is b or is reachable from it through parents."""
        return a in self.ancestors(b)

    def merge_base(self: Repo, a: str, b: str) -> str:
        """The nearest common ancestor of a and b: one no other common
        ancestor descends from; of two such (a criss-cross), the newer."""
        anc = self.ancestors(a)
        cands = []
        queue, seen = [b], set()
        while queue:
            cur = queue.pop(0)
            if not cur or cur in seen:
                continue
            seen.add(cur)
            if cur in anc:
                cands.append(cur)
                continue
            queue += self.header(cur).parents or []
        if len(cands) <= 1:
            return cands[0] if cands else ""
        best = [c for c in cands if not any(d != c and self.is_ancestor(c, d) for d in cands)]
        pick = best[0]
        for c in best[1:]:
            hc, hp = self.header(c), self.header(pick)
            if hc.time > hp.time or (hc.time == hp.time and c > pick):
                pick = c
        return pick

    def log(self: Repo) -> list[Manifest]:
        """Every version of the current branch, newest first; a version is
        always listed before its parents."""
        return self.log_from([self.latest(), self.head()])

    def log_from(self: Repo, heads: list[str]) -> list[Manifest]:
        """The versions reachable from some heads, newest first, each before its parents.

        Heads that aren't here are skipped.

        Args:
            heads: The versions to start from.

        Returns:
            The versions' headers.

        Raises:
            R3VError: The history goes round in a loop.
        """
        all_: dict[str, Manifest] = {}
        for h in heads:
            if not h or h in all_:
                continue
            try:
                self.header(h)
            except (OSError, ValueError):
                continue
            for id in self.ancestors(h):
                if id not in all_:
                    all_[id] = self.header(id)
        # How many listed versions have each version as a parent: a version is listed
        # only once all its children are (a topological sort, newest first).
        children: dict[str, int] = {}
        for m in all_.values():
            for p in m.parents or []:
                children[p] = children.get(p, 0) + 1
        out = []
        while all_:
            # Among versions whose children are all listed, the newest.
            nxt = None
            for m in all_.values():
                if children.get(m.id, 0) == 0 and (nxt is None or m.time > nxt.time or
                                                   (m.time == nxt.time and m.id > nxt.id)):
                    nxt = m
            if nxt is None:  # (each version listed waits for a newer one: a loop)
                raise R3VError("the history goes round in a loop: run dcm verify")
            out.append(nxt)
            del all_[nxt.id]
            for p in nxt.parents or []:
                children[p] -= 1
        return out

    def first_parent(self: Repo, head: str) -> list[Manifest]:
        """The main line: from head back through first parents."""
        out = []
        while head:
            m = self.header(head)
            out.append(m)
            head = m.parents[0] if m.parents else ""
        return out
