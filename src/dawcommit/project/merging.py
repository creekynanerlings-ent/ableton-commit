"""Merging versions: Live Sets setting by setting, text line by line, other
files whole; and merging a branch, or work in progress, into another.

Ported from R3V internal/project (mergework.go, mergeset.go, mergemsg.go and
the merge part of sync.go).
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..als.als import UNREADABLE, LiveSet
from ..merge.merge import merge as merge_sets
from ..merge.textmerge import hunks as text_hunks
from ..store import manifest as mf
from ..store.manifest import FileEntry, Manifest
from .branches import looks_wip
from .repo import Change, Dirty, R3VError, is_set, now_rfc3339

if TYPE_CHECKING:  # (each mixin's self: the Repo they make up, __init__.py)
    from . import Repo

SET_KEY_SEP = "#"


FILE_KEY_PREFIX = "file:"


TEXT_KEY_PREFIX = "text:"


class TouchedChanges(Dirty):
    """The merge would write or delete files that have unsaved changes.

    Attributes:
        paths: Those files.
    """
    def __init__(self, paths: list[str]) -> None:
        self.paths = paths
        shown = ", ".join(paths[:10]) + (f" and {len(paths) - 10} more" if len(paths) > 10 else "")
        R3VError.__init__(self, f"working files have changes that are not in a snapshot: the merge changes "
                                f"{shown}; commit or discard them first")


@dataclass
class ConflictItem:
    """A conflict a merge can't decide on its own, as people and the page see it.

    Attributes:
        key: What to decide it by (in MergeOptions.resolutions).
        file: The file.
        unit: What in the file: a track (e.g. AudioTrack "Bass"), or the file.
        description: What happened on each side.
        can_keep_both: ``both`` is a choice (keep theirs beside ours).
        hunk: For a text file: the hunk's number.
        base: For a text hunk: the lines as they were.
        ours: For a text hunk: our lines.
        theirs: For a text hunk: their lines.
    """
    key: str  # pass back in MergeOptions.resolutions
    file: str
    unit: str  # e.g. AudioTrack "Bass", or the file itself
    description: str
    can_keep_both: bool = False
    hunk: int = 0  # a text file's hunk (key text:<path>#<n>)
    base: dict | None = None
    ours: dict | None = None
    theirs: dict | None = None
    # One setting inside a Live Set's track (key ...#track:<id>/<setting>):
    # its value on each side, for people.
    setting: str = ""
    ours_value: str = ""
    theirs_value: str = ""

    def __str__(self) -> str:
        if self.setting:
            return f"{self.file}: {self.unit} › {self.setting}: yours {self.ours_value}, theirs {self.theirs_value}"
        if self.unit == self.file:
            return f"{self.file}: {self.description}"
        return f"{self.file}: {self.unit} {self.description}"


class MergeConflict(R3VError):
    """A merge stopped: some conflicts need a decision.

    Attributes:
        conflicts: The conflicts.
        log: What the merge did before it stopped.
    """
    code = "merge_conflict"

    def __init__(self, conflicts: list[ConflictItem], log: list[str]) -> None:
        self.conflicts = conflicts
        self.log = log
        lines = "\n  ".join(f"{c}\n      --resolve \"{c.key}=ours|theirs\"" for c in conflicts)
        super().__init__(f"{len(conflicts)} conflict(s) need a decision:\n  {lines}")


@dataclass
class MergeOptions:
    """How a merge decides conflicts.

    Attributes:
        strategy: For conflicts without a resolution: ``fail``, ``ours``,
            ``theirs`` or ``both``.
        resolutions: Choices by conflict key.
        resolved: Files as they should be, by path (from the page).
    """
    strategy: str = "fail"  # for conflicts without a resolution: fail | ours | theirs | both
    resolutions: dict[str, str] = field(default_factory=dict)  # by ConflictItem.key
    resolved: dict[str, bytes] = field(default_factory=dict)  # files as they should be, by path

    def choice(self, key: str) -> str:
        """The choice for a conflict: its resolution, else the strategy."""
        return self.resolutions.get(key) or self.strategy or "fail"

    def for_set(self, path: str) -> tuple[str, dict[str, str]]:
        """The options for one Live Set's merge.

        Args:
            path: The set's path.

        Returns:
            The strategy, and the resolutions of the set's conflicts by their key
            inside the set.
        """
        prefix = path + SET_KEY_SEP
        return self.strategy or "fail", {k[len(prefix):]: v for k, v in self.resolutions.items()
                                         if k.startswith(prefix)}


class MergeMixin:
    # --- merging ---

    """The Repo's merging: of files, Live Sets track by track, and text files hunk by hunk."""
    def merge_set(self: Repo, path: str, base_hash: str, ours_hash: str, theirs_hash: str,
                  opts: MergeOptions) -> tuple[FileEntry, list[str], list[ConflictItem]]:
        """One Live Set changed on both sides, merged track by track."""
        sets = []
        for h in (base_hash, ours_hash, theirs_hash):
            try:
                sets.append(LiveSet.from_gzip(self.read_object(h)))
            except UNREADABLE as e:
                raise R3VError(f"{path}: {e}") from None
        strategy, resolutions = opts.for_set(path)
        res = merge_sets(sets[0], sets[1], sets[2], strategy, resolutions)
        if res.issues:
            raise R3VError(f"{path}: merge produced an invalid set:\n{res.report()}")
        log = [f"{path}: {l}" for l in res.log]
        conflicts = []
        for c in res.conflicts:
            if c.unresolved:
                whole_track = c.key.startswith("track:") and "/" not in c.key
                conflicts.append(ConflictItem(key=path + SET_KEY_SEP + c.key, file=path, unit=c.unit,
                                              description=c.description, can_keep_both=whole_track,
                                              setting=c.setting, ours_value=c.ours_value,
                                              theirs_value=c.theirs_value))
            else:
                log.append(f"{path}: {c.unit} {c.description} -> {c.resolution}")
        h = self.store.put_bytes(res.merged.gzip())
        return FileEntry(path, h, os.path.getsize(self.store.path(h))), log, conflicts

    def merge_text(self: Repo, path: str, base_hash: str, ours_hash: str, theirs_hash: str,
                   opts: MergeOptions) -> tuple[FileEntry | None, list[str], list[ConflictItem]]:
        """A text file changed on both sides, merged line by line; the hunks
        both changed are decided one by one (text:<path>#<n>)."""
        data = [self.read_object(h) for h in (base_hash, ours_hash, theirs_hash)]
        if any(b"\0" in d for d in data):
            return None, [], []  # not text
        try:
            for d in data:
                d.decode("utf-8")
        except UnicodeDecodeError:
            return None, [], []
        res = text_hunks(*data)
        hs = res.hunks()
        choices, conflicts, log = [], [], []
        for n, h in enumerate(hs, 1):
            key = f"{TEXT_KEY_PREFIX}{path}#{n}"
            c = opts.choice(key)
            if c in ("ours", "theirs", "both"):
                choices.append(c)
                log.append(f"{path}: lines changed on both sides -> {c}")
            else:
                conflicts.append(ConflictItem(key=key, file=path, unit=f"{path} hunk {n}",
                                              description="lines changed on both sides", can_keep_both=True, hunk=n,
                                              base=h.base.to_json(), ours=h.ours.to_json(), theirs=h.theirs.to_json()))
        if conflicts:
            return None, [], conflicts
        merged = res.resolve(choices)
        if path.lower().endswith(".json") and _breaks_json(data, merged):
            return None, [], []
        stored = self.store.put_bytes(merged)
        return FileEntry(path, stored, len(merged)), log, []

    def merge_manifests(self: Repo, base: Manifest, ours: Manifest, theirs: Manifest,
                        opts: MergeOptions) -> tuple[Manifest, list[str]]:
        """3-way merges file lists; Live Sets changed on both sides merged track
        by track."""
        bf, of, tf = base.file_map(), ours.file_map(), theirs.file_map()
        log: list[str] = []

        # Moves one side made, applied to the other side's file list and to the base's,
        # so the three lists compare by the file's new path (the other side's edits
        # follow the file to where it went).
        def follow(moves, other: dict[str, FileEntry], who: str) -> None:
            for m in moves:
                e = other.get(m.from_)
                if e is not None and m.to not in other:
                    del other[m.from_]
                    other[m.to] = FileEntry(m.to, e.hash, e.size)
                    if e.hash != (bf[m.from_].hash if m.from_ in bf else ""):
                        log.append(f"{m.from_}: moved by {who} to {m.to}; the other side's changes follow it")
                e = bf.get(m.from_)
                if e is not None:
                    del bf[m.from_]
                    bf[m.to] = FileEntry(m.to, e.hash, e.size)

        ours_moves, theirs_moves = self.renames_between(base, ours), self.renames_between(base, theirs)
        # A file both sides moved, to different places: ours' place wins.
        moved_by_us = {m.from_: m.to for m in ours_moves}
        theirs_only = []
        for m in theirs_moves:
            to = moved_by_us.get(m.from_)
            if to is not None:
                if to != m.to:
                    e = tf.pop(m.to, None)
                    if e is not None:
                        tf[to] = FileEntry(to, e.hash, e.size)
                    log.append(f"{m.from_}: moved to {to} by you and to {m.to} by others -> kept yours")
                continue
            theirs_only.append(m)
        follow(ours_moves, tf, "you")
        follow(theirs_only, of, "others")

        paths = set(bf) | set(of) | set(tf)
        files: list[FileEntry] = []
        conflicts: list[ConflictItem] = []
        none = FileEntry("", "", 0)
        # Each path, by the content hash on each side ("" where the file isn't there).
        for p in sorted(paths, key=lambda s: s.encode("utf-8", "surrogateescape")):
            b, o, t = bf.get(p, none), of.get(p, none), tf.get(p, none)
            if o.hash == t.hash or t.hash == b.hash:  # both the same, or theirs left it as it was: ours (nothing, if ours deleted it)
                if o.hash:
                    files.append(o)
                continue
            if o.hash == b.hash:  # only theirs changed it (or deleted it)
                if t.hash:
                    files.append(t)
                    log.append("took theirs: " + p)
                else:
                    log.append("deleted (theirs): " + p)
                continue
            # Changed on both sides.
            if p in opts.resolved:  # the page sent the file as it should be
                h = self.store.put_bytes(opts.resolved[p])
                files.append(FileEntry(p, h, len(opts.resolved[p])))
                log.append(p + ": changed on both sides -> as given")
                continue
            if is_set(p) and b.hash and o.hash and t.hash:  # a Live Set both changed: merged track by track
                entry, set_log, set_conflicts = self.merge_set(p, b.hash, o.hash, t.hash, opts)
                log += set_log
                conflicts += set_conflicts
                files.append(entry)
                continue
            # Another file both changed: merged line by line when it's text.
            if b.hash and o.hash and t.hash and self.rules().handler(p).merge != "ableton-set":
                text_entry, text_log, hunks = self.merge_text(p, b.hash, o.hash, t.hash, opts)
                if text_entry is not None:
                    files.append(text_entry)
                    log.append(p + ": changed on both sides -> merged")
                    log += text_log
                    continue
                if hunks:  # decided hunk by hunk: the file stays out until all are
                    conflicts += hunks
                    continue
            # Still undecided (binary, or one side deleted it): the choice for the whole
            # file decides; without one it's a conflict.
            what = "changed on both sides"
            if not o.hash:
                what = "deleted by you, changed by others"
            elif not t.hash:
                what = "changed by you, deleted by others"
            key = FILE_KEY_PREFIX + p
            c = opts.choice(key)
            if c == "theirs":
                if t.hash:
                    files.append(t)
                log.append(f"{p}: {what} -> took theirs")
            elif c == "both":
                if o.hash:
                    files.append(o)
                if t.hash:
                    alt = FileEntry(theirs_name(p, paths), t.hash, t.size)
                    files.append(alt)
                    log.append(f"{p}: {what} -> kept both (theirs as {alt.path})")
            elif c == "ours":
                if o.hash:
                    files.append(o)
                log.append(f"{p}: {what} -> kept yours")
            else:
                conflicts.append(ConflictItem(key=key, file=p, unit=p, description=what,
                                              can_keep_both=bool(o.hash and t.hash)))
        if conflicts:
            raise MergeConflict(conflicts, log)
        files.sort(key=lambda f: f.path.encode("utf-8", "surrogateescape"))
        author_id, author = self.identity()
        merged = Manifest(version=mf.FORMAT, parents=[ours.id, theirs.id], author=author, author_id=author_id,
                     time=now_rfc3339(), message="Merge versions", files=files)
        ext: dict[str, FileEntry] = {}
        # Samples outside the project, packs and missing samples: from both sides.
        for e in (theirs.external or []) + (ours.external or []):
            ext[e.path] = e  # ours wins
        merged.external = sorted(ext.values(), key=lambda e: e.path.encode("utf-8", "surrogateescape")) or None
        merged.packs = sorted(set(ours.packs or []) | set(theirs.packs or [])) or None
        merged.missing = sorted(set(ours.missing or []) | set(theirs.missing or [])) or None
        return merged, log

    def merge_with(self: Repo, ours: str, theirs: str, opts: MergeOptions, message: str) -> tuple[Manifest, list[str]]:
        """A merge version of ours and theirs (saved, not checked out)."""
        base_id = self.merge_base(ours, theirs)
        o, t = self.load(ours), self.load(theirs)
        b = self.load(base_id) if base_id else Manifest(files=[])
        self.ensure_hashes([f.hash for m in (b, o, t) for f in m.files or [] if is_set(f.path)])
        m, log = self.merge_manifests(b, o, t, opts)
        m.message = message
        self.save(m)
        return m, log

    def incoming(self: Repo, head: str, target: str) -> list[Manifest]:
        """The versions reachable from target and not from head, newest
        first."""
        have = self.ancestors(head) if head else set()
        out = [self.header(id) for id in self.ancestors(target) if id not in have]
        out.sort(key=lambda m: m.time, reverse=True)
        return out

    def merge_message(self: Repo, name: str, target: str) -> str:
        """What a merge says when its description is left empty: how many
        versions come in, and their titles."""
        plain = "Merge branch " + name
        incoming = self.incoming(self.latest(), target)
        titles, seen = [], set()
        for m in _oldest_first(incoming):
            title = mf.title(m.message).strip()
            if len(m.parents or []) > 1 or not title or looks_wip(title) or title in seen:
                continue
            seen.add(title)
            titles.append(title)
        if not titles:
            return plain
        n = "1 version" if len(incoming) == 1 else f"{len(incoming)} versions"
        lines = [f"Merge {name}: {n}"]
        for i, t in enumerate(titles):
            if i == 10:
                lines.append(f"… and {len(titles) - i} more")
                break
            lines.append("- " + t)
        return "\n".join(lines)

    def merge_branch(self: Repo, name: str, message: str, opts: MergeOptions) -> dict:
        """Merges another branch's latest version into this one. Uncommitted
        changes stay unless the merge writes or deletes their files."""
        self.guard_latest()
        name = self.resolve_branch(name)
        if name == self.branch_name():
            raise R3VError("that is the branch you are on")
        target = self.branch_heads()[name]
        head = self.head()
        if not target:
            raise R3VError(f'branch "{name}" has no versions yet')
        if not head:
            raise R3VError("save a first version before merging")
        if self.is_ancestor(target, head):
            return {"action": "up-to-date", "from": head, "to": head, "saved": None, "merged": [], "relinked": []}
        if not message:
            message = self.merge_message(name, target)
        changes = self.status()
        if changes:
            return self.merge_keeping_work(head, target, opts, message, changes)
        merged, log = self.merge_with(head, target, opts, message)
        notes = self.put_files(merged, merged.id, merged.id)
        self.set_branch_head(self.branch_name(), merged.id)
        out = {"action": "merged", "from": head, "to": merged.id, "saved": merged.id, "merged": log, "relinked": notes}
        if merged.files == self.load(target).files:
            out["same_files_as"] = target
        return out

    def merge_keeping_work(self: Repo, head: str, target: str, opts: MergeOptions, message: str,
                           changes: list[Change]) -> dict:
        """Merges target into HEAD while the working files have changes not
        committed: allowed when what comes in writes or deletes none of the
        changed files, refused naming them otherwise. A Live Set is the
        exception (Live re-saves it all the time): its uncommitted changes
        are merged into what comes in, value by value, and only a value both
        changed refuses the merge."""
        dirty, sets = self.dirty_paths(changes)
        theirs = self.load(target)
        base_id = self.merge_base(head, target)
        parted = self.load(base_id) if base_id else Manifest(files=[])
        touched_changes(dirty - sets, parted, theirs)
        merged, log = self.merge_with(head, target, opts, message)
        notes = self.put_keeping_work(self.load(head), merged, changes, "merging", "a merge")
        return {"action": "merged", "from": head, "to": merged.id, "saved": merged.id, "merged": log,
                "relinked": notes, "kept_work": True}

    def dirty_paths(self: Repo, changes: list[Change]) -> tuple[set[str], set[str]]:
        """The paths uncommitted changes are in, and of those the Live Sets
        that are merged with what comes (not refused)."""
        dirty = {c.path for c in changes} | {c.from_ for c in changes if c.from_}
        sets = {c.path for c in changes if c.status == "modified" and is_set(c.path)
                and self.rules().handler(c.path).merge == "ableton-set"}
        return dirty, sets

    def put_keeping_work(self: Repo, base: Manifest, result: Manifest, changes: list[Change],
                         doing: str, what: str) -> list[str]:
        """Puts the saved version result (made from base, HEAD) in place with
        the uncommitted changes kept on top: refused (TouchedChanges, result
        removed) when result writes a changed file other than a Live Set, or
        when a set's uncommitted change clashes with it. Moves the branch to
        result; returns the relink notes."""
        dirty, sets = self.dirty_paths(changes)
        try:
            touched_changes(dirty - sets, base, result)
        except TouchedChanges:
            os.remove(self.snapshot_path(result.id))
            raise
        with self.every_change():
            work, ix = self.working_manifest(f"Uncommitted work, kept while {doing}")
        self.save(work)
        try:
            # The uncommitted changes on top: no choices here (they'd be
            # mixed up with the merge's own), a clash refuses.
            files, _ = self.merge_manifests(base, work, result, MergeOptions())
        except MergeConflict as e:
            os.remove(self.snapshot_path(result.id))
            raise TouchedChanges(sorted({c.file for c in e.conflicts} & sets) or sorted(sets)) from None
        ix.save()
        notes = self.put_files(files, result.id, "work " + work.id)
        files.parents, files.message = [result.id], f"Uncommitted work with {what} around it"
        self.save(files)
        self.keep_work(work.id, files.id)
        self.set_branch_head(self.branch_name(), result.id)
        return notes

    def preview_merge(self: Repo, name: str) -> dict:
        """What merging branch name would bring in and what conflicts, without
        changing anything."""
        name = self.resolve_branch(name)
        target = self.branch_heads()[name]
        head = self.head()
        incoming = self.incoming(head, target) if target else []
        out = {"action": "merge", "versions": incoming, "changes": [], "conflicts": [],
               "message": self.merge_message(name, target) if target else ""}
        if not target or not head or self.is_ancestor(target, head):
            out["action"] = "up-to-date"
            return out
        base_id = self.merge_base(head, target)
        b = self.load(base_id) if base_id else Manifest(files=[])
        o, t = self.load(head), self.load(target)
        try:
            m, _ = self.merge_manifests(b, o, t, MergeOptions("fail"))
            out["changes"] = file_changes(o, m)
            if m.files == t.files:
                out["same_files_as"] = target
        except MergeConflict as e:
            out["conflicts"] = e.conflicts
            out["changes"] = changes_either_way(lambda opts: (o, self.merge_manifests(b, o, t, opts)[0]))
        return out


def touched_changes(dirty: set[str], a: Manifest, b: Manifest) -> None:
    """Fails when going from a to b writes or deletes a path in dirty. A
    change of the rules (.r3v.yaml) touches every change."""
    from .rules import FILE_NAME

    af, bf = a.file_map(), b.file_map()

    def h(m, p):
        return m[p].hash if p in m else ""

    rules = h(af, FILE_NAME) != h(bf, FILE_NAME)
    hit = sorted(p for p in dirty if rules or h(af, p) != h(bf, p))
    if hit:
        raise TouchedChanges(hit)


def changes_either_way(result: Callable[[MergeOptions], tuple[Manifest, Manifest]]) -> list[Change]:
    """The files a merge or undo with conflicts changes, whichever way they
    are settled: what keeping yours changes, and what taking theirs does."""
    seen: dict[str, Change] = {}
    for strategy in ("ours", "theirs"):
        try:
            before, after = result(MergeOptions(strategy))
        except MergeConflict:  # pragma: no cover - ours/theirs settle every conflict
            continue
        for c in file_changes(before, after):
            seen.setdefault(c.path, c)
    return sorted(seen.values(), key=lambda c: c.path)


def file_changes(a: Manifest, b: Manifest) -> list[Change]:
    """The files that differ from version a to version b."""
    af, bf = a.file_map(), b.file_map()
    out = []
    for p in sorted(set(af) | set(bf)):
        if p not in af:
            out.append(Change(p, "added"))
        elif p not in bf:
            out.append(Change(p, "deleted"))
        elif af[p].hash != bf[p].hash:
            out.append(Change(p, "modified"))
    return out


def theirs_name(p: str, taken: set[str]) -> str:
    """"<name> (theirs)<ext>", not colliding with existing paths."""
    base = p.rsplit("/", 1)[-1]
    i = base.rfind(".")
    ext = base[i:] if i > 0 else ""
    stem = p[: len(p) - len(ext)]
    name = f"{stem} (theirs){ext}"
    n = 2
    while name in taken:
        name = f"{stem} (theirs {n}){ext}"
        n += 1
    taken.add(name)
    return name


def _breaks_json(data: list[bytes], merged: bytes) -> bool:
    """Whether a text merge turned valid JSON files into invalid JSON."""
    def valid(b: bytes) -> bool:
        try:
            json.loads(b)
            return True
        except ValueError:
            return False

    return all(valid(d) for d in data) and not valid(merged)


def _oldest_first(vs: list[Manifest]) -> list[Manifest]:
    """Each after its parents among them, the older first where either could
    come."""
    ids = {m.id for m in vs}
    waiting = {m.id: sum(1 for p in m.parents or [] if p in ids) for m in vs}
    left = sorted(vs, key=lambda m: (m.time, m.id))
    out = []
    while left:
        i = 0
        while i < len(left) - 1 and waiting[left[i].id] > 0:
            i += 1
        m = left.pop(i)
        out.append(m)
        for c in left:
            waiting[c.id] -= sum(1 for p in c.parents or [] if p == m.id)
    return out
