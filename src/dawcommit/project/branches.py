"""Branches on this computer: starting, switching, archiving, deleting.

Ported from R3V internal/project (branch.go). R3V keeps branches in a team's
storage; here they are files in .r3v/branches, one per branch, holding its
latest version's id as R3V's team storage does.
"""

from __future__ import annotations

import json
import os
import re
from typing import TYPE_CHECKING

from .. import gojson
from ..store import manifest as mf
from ..store.store import write_atomic
from .repo import R3VError, now_rfc3339

if TYPE_CHECKING:  # (each mixin's self: the Repo they make up, __init__.py)
    from . import Repo

BRANCHES_DIR = "branches"


ARCHIVED_DIR = "branches-archived"


_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


_WIP = re.compile(r"(?i)\b(wip|draft|not for merge|do not merge)\b")


class NoBranch(R3VError):
    """There's no branch by that name.

    Attributes:
        suggestion: The branch probably meant ("" when none is close).
    """
    def __init__(self, name: str, suggestion: str = "") -> None:
        self.suggestion = suggestion
        msg = f'no branch "{name}"'
        if suggestion:
            msg += f' (did you mean "{suggestion}"?)'
        super().__init__(msg)


def check_branch_name(name: str) -> str:
    """A branch name, trimmed, when it can name a file on every system.

    Args:
        name: The name asked for.

    Returns:
        The name without surrounding spaces.

    Raises:
        R3VError: It's empty, too long (over 100), ends in a dot or space, or has
            a character Windows or a Mac can't take in a file name.
    """
    name = name.strip()
    if not name or name in (".", "..") or _BAD_NAME.search(name) or name.endswith((".", " ")) or len(name) > 100:
        raise R3VError(f'"{name}" can\'t be a branch name here (no / \\ : * ? " < > |, not ending in a dot)')
    return name


def looks_wip(message: str) -> bool:
    """Whether a version's title says it's work in progress (``wip``, ``draft``, ...)."""
    return bool(_WIP.search(mf.title(message)))


class BranchMixin:
    # --- branches ---

    """The Repo's branches: their heads, starting, switching, archiving and deleting them."""
    def _branch_path(self: Repo, name: str) -> str:
        """The file that holds a branch's head."""
        return os.path.join(self.dir, BRANCHES_DIR, name)

    def branch_heads(self: Repo) -> dict[str, str]:
        """Every branch here and its latest version (the current one: the
        version the project's branch is at)."""
        heads: dict[str, str] = {}
        d = os.path.join(self.dir, BRANCHES_DIR)
        if os.path.isdir(d):
            for name in os.listdir(d):
                try:
                    with open(os.path.join(d, name)) as f:
                        h = f.read().strip()
                except OSError:
                    continue
                if mf.valid_hash(h):
                    heads[name] = h
        cur = self.latest()
        if cur:
            heads[self.branch_name()] = cur
        elif self.branch_name() not in heads:
            heads[self.branch_name()] = ""
        return heads

    def set_branch_head(self: Repo, name: str, id: str) -> None:
        """Points a branch at a version (made when it doesn't exist)."""
        write_atomic(self._branch_path(name), (id + "\n").encode())

    def resolve_branch(self: Repo, name: str) -> str:
        """A branch's name as it's kept, case aside.

        Args:
            name: The name asked for.

        Returns:
            The branch's name.

        Raises:
            NoBranch: There's none by that name (with the closest as a suggestion).
        """
        heads = self.branch_heads()
        if name in heads:
            return name
        for k in heads:  # case aside
            if k.lower() == name.lower():
                return k
        raise NoBranch(name, closest_name(name, list(heads)))

    def create_branch(self: Repo, name: str, from_: str = "", switch: bool = True) -> str:
        """Starts a branch at the version the project is on and goes on with
        it: changes not committed come along (R3V's CreateBranch). With from_
        (a branch's latest, or a version) it starts there and the project
        switches to it as switch_branch does. Returns its head."""
        name = check_branch_name(name)
        if not self.head():
            raise R3VError("save a first version before creating branches")
        heads = self.branch_heads()
        if any(k.lower() == name.lower() for k in heads) or os.path.exists(os.path.join(self.dir, ARCHIVED_DIR, name)):
            raise R3VError(f'branch "{name}" already exists')
        head = self.head()
        if from_:
            try:
                head = heads[self.resolve_branch(from_)]
            except NoBranch:
                head = self.resolve(from_)
        if self.latest():
            self.set_branch_head(self.branch_name(), self.latest())
        self.set_branch_head(name, head)
        if switch and not from_:
            # A branch started from an older version continues from there.
            self.config.branch, self.config.tip = name, ""
            self.save_config()
        return head

    def switch_branch(self: Repo, name: str, force: bool = False) -> dict:
        """Follows another branch: its latest version's files, the changes
        here parked (force: discarded) and that branch's own brought back."""
        self.guard_latest()
        name = self.resolve_branch(name)
        target = self.branch_heads()[name]
        if not target:
            raise R3VError(f'branch "{name}" has no versions yet')
        m = self.load(target)
        self.ensure_hashes(m.objects())
        frm = self.head()
        if self.latest():
            self.set_branch_head(self.branch_name(), self.latest())
        if force:
            _, notes = self.checkout(target, True)
            park = None
        else:
            park, notes = self.switch_keeping(m, name, "")
        self.config.branch = name
        self.config.tip = ""
        self.save_config()
        self.arrived()
        return {"from": frm, "to": target, "relinked": notes, "park": park}

    def archive_branch(self: Repo, name: str) -> None:
        """Archives a branch: it leaves the list, its versions stay.

        Args:
            name: The branch.

        Raises:
            NoBranch: There's no such branch.
            R3VError: It's main, or the branch the project is on.
        """
        name = self.resolve_branch(name)
        if name == "main":
            raise R3VError("main can't be archived")
        if name == self.branch_name():
            raise R3VError("you are on that branch: switch to another first")
        head = self.branch_heads()[name]
        os.makedirs(os.path.join(self.dir, ARCHIVED_DIR), exist_ok=True)
        rec = {"head": head, "by": self.identity()[1], "time": now_rfc3339()}
        write_atomic(os.path.join(self.dir, ARCHIVED_DIR, name), (gojson.marshal_indent(rec) + "\n").encode())
        os.remove(self._branch_path(name))

    def archived_branches(self: Repo) -> list[dict]:
        """The archived branches, by name: their head, who archived them and when."""
        d = os.path.join(self.dir, ARCHIVED_DIR)
        out = []
        for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            try:
                with open(os.path.join(d, name), "rb") as f:
                    rec = json.loads(f.read())
            except (OSError, ValueError):
                continue
            out.append({"key": name, "name": name, "head": rec.get("head", ""), "by": "", "by_name": rec.get("by", ""),
                        "time": rec.get("time", "")})
        return out

    def unarchive_branch(self: Repo, name: str) -> None:
        """Puts an archived branch back on the list.

        Args:
            name: The archived branch.

        Raises:
            R3VError: There's no archived branch by that name, or a branch by that
                name exists again.
        """
        p = os.path.join(self.dir, ARCHIVED_DIR, name)
        try:
            with open(p, "rb") as f:
                rec = json.loads(f.read())
        except (OSError, ValueError):
            raise R3VError(f'no archived branch "{name}"') from None
        if name in self.branch_heads():
            raise R3VError(f'branch "{name}" exists again: archive or rename it first')
        self.set_branch_head(name, rec["head"])
        os.remove(p)

    def delete_branch(self: Repo, name: str) -> None:
        """Deletes an archived branch for good (its versions others don't
        have stay on this computer until cleaned up)."""
        p = os.path.join(self.dir, ARCHIVED_DIR, name)
        if not os.path.exists(p):
            if name in self.branch_heads():
                raise R3VError(f'archive branch "{name}" first (dcm branch archive {name})')
            raise R3VError(f'no archived branch "{name}"')
        os.remove(p)


def closest_name(name: str, names: list[str]) -> str:
    """The branch meant, when one asked for isn't there: the same but for
    case, separators or a typo or two."""
    norm = lambda s: re.sub(r"[\s/_.-]+", "-", s.lower())  # noqa: E731
    for n in names:
        if norm(n) == norm(name):
            return n
    best, best_d = "", 3
    for n in names:
        d = _edit_distance(name.lower(), n.lower())
        if d < best_d:
            best, best_d = n, d
    return best


def _edit_distance(a: str, b: str) -> int:
    """The Levenshtein distance between two strings."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]
