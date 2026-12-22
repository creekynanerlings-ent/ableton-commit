"""What changed in the project folder since the version it is on: files
added, changed, deleted and moved, and in Live Sets what changed in them.

Ported from R3V internal/project (status.go, renames.go).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..als.als import UNREADABLE, LiveSet
from ..diff.diff import SetDiff
from ..diff.diff import diff as set_diff
from ..diff.textdiff import diff as text_diff
from ..diff.textdiff import split as text_split
from ..store.manifest import FileEntry, Manifest
from .repo import Change, R3VError, is_set

if TYPE_CHECKING:  # (each mixin's self: the Repo they make up, __init__.py)
    from . import Repo

# Moves: how alike a file gone and one added must be (R3V renames.go).
SIMILAR_ENOUGH = 0.5
MAX_SIMILAR_SIZE = 1 << 20
MAX_SIMILAR_WORK = 2500

class StatusMixin:
    # --- status ---

    """The Repo's status: what changed in the working files, moves and Live Set diffs included."""
    def status(self: Repo, read_only: bool = False) -> list[Change]:
        """The working files compared with HEAD."""
        ix = self.load_index()
        files = self.working_files(ix)
        if not read_only:
            ix.save()
        return self.compare(files)[0]

    def compare(self: Repo, files: list[FileEntry]) -> tuple[list[Change], dict[str, FileEntry]]:
        """Compares working files with the version the project is on.

        Args:
            files: The working files.

        Returns:
            The changes (added, modified, deleted, untracked, renamed), sorted by
            path, and the version's files by path.
        """
        head = self.load(self.head()).file_map() if self.head() else {}
        out: list[Change] = []
        seen = set()
        for f in files:
            seen.add(f.path)
            old = head.get(f.path)
            if old is None:
                out.append(Change(f.path, "added"))
            elif old.hash != f.hash:
                c = Change(f.path, "modified")
                if is_set(f.path):
                    c.set_diff = self.working_set_diff(old.hash, f.hash, f.path)
                out.append(c)
        rules = self.rules()
        for path in head:
            if path in seen:
                continue
            status = "deleted"
            if os.path.exists(self.abs(path)) and rules.ignored(path, False):
                status = "untracked"
            out.append(Change(path, status))
        out = self.pair_moves(out, head, files)
        out.sort(key=lambda c: c.path.encode("utf-8", "surrogateescape"))
        return out, head

    def pair_moves(self: Repo, changes: list[Change], head: dict[str, FileEntry], files: list[FileEntry]) -> list[Change]:
        """A deleted file and an added one that are the same file moved: one
        "renamed" change."""
        now = {f.path: f for f in files}
        gone = [head[c.path] for c in changes if c.status == "deleted"]
        added = [now[c.path] for c in changes if c.status == "added"]
        if not gone or not added:
            return changes
        moves = find_renames(gone, added, lambda f, old: self.stored_content(f) if old else self.working_content(f))
        if not moves:
            return changes
        frm = {m.to: m for m in moves}
        moved = {m.from_ for m in moves}
        out = []
        for c in changes:
            if c.status == "deleted" and c.path in moved:
                continue  # shown as where it went
            if c.status == "added" and c.path in frm:
                m = frm[c.path]
                c = Change(c.path, "renamed", from_=m.from_, edited=not m.same)
            out.append(c)
        return out

    def stored_content(self: Repo, f: FileEntry) -> bytes | None:
        """A stored file's content, for telling moves by similar content.

        Args:
            f: The file's entry in a version.

        Returns:
            Up to MAX_SIMILAR_SIZE + 1 bytes of it, or None when it isn't here.
        """
        p = self.local_copy(f.hash)
        if not p:
            return None
        try:
            with open(p, "rb") as fh:
                return fh.read(MAX_SIMILAR_SIZE + 1)
        except OSError:
            return None

    def working_content(self: Repo, f: FileEntry) -> bytes | None:
        """A working file's content, for telling moves by similar content.

        Args:
            f: The file's entry.

        Returns:
            Up to MAX_SIMILAR_SIZE + 1 bytes of it, or None when it can't be read.
        """
        try:
            with open(self.abs(f.path), "rb") as fh:
                return fh.read(MAX_SIMILAR_SIZE + 1)
        except OSError:
            return None

    def renames_between(self: Repo, a: Manifest, b: Manifest) -> list[Renamed]:
        """The files moved between two versions.

        Args:
            a: The older version.
            b: The newer version.

        Returns:
            The moves: a file gone from ``a`` paired with one new in ``b`` with the
            same or similar content.
        """
        af, bf = a.file_map(), b.file_map()
        gone = [f for f in a.files or [] if f.path not in bf]
        added = [f for f in b.files or [] if f.path not in af]
        if not gone or not added:
            return []
        return find_renames(gone, added, lambda f, _old: self.stored_content(f))

    def working_set_diff(self: Repo, old_hash: str, new_hash: str, rel: str) -> SetDiff | None:
        """A set in the project folder compared with a stored version of it."""
        try:
            old = LiveSet.from_gzip(self.read_object(old_hash))
            cur = LiveSet.load(self.abs(rel))
        except (*UNREADABLE, R3VError):  # e.g. Live is writing the file right now
            return None
        return set_diff(old, cur)

    def stored_set_diff(self: Repo, old_hash: str, new_hash: str) -> SetDiff | None:
        """What changed between two stored Live Sets.

        Args:
            old_hash: The older set's hash.
            new_hash: The newer set's hash.

        Returns:
            The set diff, or None when either set isn't here or can't be read.
        """
        try:
            old, new = LiveSet.from_gzip(self.read_object(old_hash)), LiveSet.from_gzip(self.read_object(new_hash))
        except (*UNREADABLE, R3VError):  # (a version from a team: its set isn't here)
            return None
        return set_diff(old, new)


@dataclass
class Renamed:
    """A file moved.

    Attributes:
        from_: Where it was.
        to: Where it is.
        same: Its content is the same (else: similar text).
    """
    from_: str
    to: str
    same: bool  # same content (else: similar text)


def _ext(p: str) -> str:
    """A path's extension, with the dot ("" when none)."""
    base = p.rsplit("/", 1)[-1]
    i = base.rfind(".")
    return base[i:] if i >= 0 else ""


def _base(p: str) -> str:
    """A path's last part (the file's name)."""
    return p.rsplit("/", 1)[-1]


def find_renames(gone: list[FileEntry], added: list[FileEntry], content) -> list[Renamed]:
    """Pairs gone files with new ones: same content (preferring the same
    file name), else similar text of the same kind. content(f, old) reads a
    file's bytes (None when it isn't at hand). Ported from R3V renames.go."""
    out: list[Renamed] = []
    by_hash: dict[str, list[FileEntry]] = {}
    for g in gone:
        by_hash.setdefault(g.hash, []).append(g)
    used_gone: set[str] = set()
    rest_added = []
    # First the same content, by hash: a gone file with the same name is preferred,
    # else the first one not yet paired.
    for a in added:
        cands = by_hash.get(a.hash, [])
        pick = -1
        for i, c in enumerate(cands):
            if c.path not in used_gone and (pick < 0 or _base(c.path) == _base(a.path)):
                pick = i
                if _base(c.path) == _base(a.path):
                    break
        if pick < 0:
            rest_added.append(a)
            continue
        used_gone.add(cands[pick].path)
        out.append(Renamed(cands[pick].path, a.path, True))
    rest_gone = [g for g in gone if g.path not in used_gone]
    # Then similar text, unless comparing every pair would be too slow.
    if len(rest_gone) * len(rest_added) > MAX_SIMILAR_WORK or not rest_gone or not rest_added:
        return out

    def text(f: FileEntry, old: bool) -> list[str] | None:
        if f.size > MAX_SIMILAR_SIZE:
            return None
        data = content(f, old)
        if data is None or b"\0" in data:
            return None
        try:
            return text_split(data.decode("utf-8"))
        except UnicodeDecodeError:
            return None

    gone_text = {i: t for i, g in enumerate(rest_gone) if (t := text(g, True)) is not None}
    alike: list[tuple[int, int, float]] = []  # (gone, added, how alike)
    for j, a in enumerate(rest_added):
        at = text(a, False)
        if at is None:
            continue
        for i, g in enumerate(rest_gone):
            gt = gone_text.get(i)
            if gt is None or _ext(g.path).lower() != _ext(a.path).lower():
                continue
            s = similarity(gt, at)
            if s >= SIMILAR_ENOUGH:
                alike.append((i, j, s))
    # The most alike pairs first, each file in one pair at most (a greedy match).
    alike.sort(key=lambda c: -c[2])
    taken_g, taken_a = set(), set()
    for i, j, _ in alike:
        if i in taken_g or j in taken_a:
            continue
        taken_g.add(i)
        taken_a.add(j)
        out.append(Renamed(rest_gone[i].path, rest_added[j].path, False))
    return out


def similarity(a: list[str], b: list[str]) -> float:
    """The share of lines both keep (0 to 1)."""
    if not a and not b:
        return 1.0
    same = sum(1 for op in text_diff(a, b) if op.kind == "=")
    return 2 * same / (len(a) + len(b))
