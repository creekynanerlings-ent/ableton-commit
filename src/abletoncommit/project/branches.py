"""Branches on this computer, parking uncommitted changes when switching,
and merging versions (Live Sets track by track, text line by line).

Ported from R3V internal/project (branch.go, parked.go, mergework.go,
mergeset.go, mergemsg.go and the merge part of sync.go). R3V keeps branches
in a team's storage; here they are files in .r3v/branches, one per branch,
holding its latest version's id as R3V's team storage does.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

from .. import gojson
from ..als.als import LiveSet
from ..merge.merge import merge as merge_sets
from ..merge.textmerge import hunks as text_hunks
from ..store import manifest as mf
from ..store.manifest import FileEntry, Manifest
from ..store.store import write_atomic
from .repo import Change, Dirty, NothingToSnapshot, OlderVersion, R3VError, is_set, now_rfc3339, short

BRANCHES_DIR = "branches"
ARCHIVED_DIR = "branches-archived"
PARKED_DIR = "parked"
ARRIVED_FILE = "arrived"
KEPT_WORK_FILE = "kept-work"
SET_KEY_SEP = "#"
FILE_KEY_PREFIX = "file:"
TEXT_KEY_PREFIX = "text:"

_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WIP = re.compile(r"(?i)\b(wip|draft|not for merge|do not merge)\b")


class NoBranch(R3VError):
    def __init__(self, name: str, suggestion: str = "") -> None:
        self.suggestion = suggestion
        msg = f'no branch "{name}"'
        if suggestion:
            msg += f' (did you mean "{suggestion}"?)'
        super().__init__(msg)


class ParkedHere(R3VError):
    code = "changes_parked_here"

    def __init__(self) -> None:
        super().__init__("changes are parked here already: bring them back or discard them first")


class TouchedChanges(Dirty):
    def __init__(self, paths: list[str]) -> None:
        self.paths = paths
        shown = ", ".join(paths[:10]) + (f" and {len(paths) - 10} more" if len(paths) > 10 else "")
        R3VError.__init__(self, f"working files have changes that are not in a snapshot: the merge changes "
                                f"{shown}; commit or discard them first")


@dataclass
class ConflictItem:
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
    code = "merge_conflict"

    def __init__(self, conflicts: list[ConflictItem], log: list[str]) -> None:
        self.conflicts = conflicts
        self.log = log
        lines = "\n  ".join(f"{c}\n      --resolve \"{c.key}=ours|theirs\"" for c in conflicts)
        super().__init__(f"{len(conflicts)} conflict(s) need a decision:\n  {lines}")


@dataclass
class MergeOptions:
    strategy: str = "fail"  # for conflicts without a resolution: fail | ours | theirs | both
    resolutions: dict[str, str] = field(default_factory=dict)  # by ConflictItem.key
    resolved: dict[str, bytes] = field(default_factory=dict)  # files as they should be, by path

    def choice(self, key: str) -> str:
        return self.resolutions.get(key) or self.strategy or "fail"

    def for_set(self, path: str) -> tuple[str, dict[str, str]]:
        prefix = path + SET_KEY_SEP
        return self.strategy or "fail", {k[len(prefix):]: v for k, v in self.resolutions.items()
                                         if k.startswith(prefix)}


def check_branch_name(name: str) -> str:
    name = name.strip()
    if not name or name in (".", "..") or _BAD_NAME.search(name) or name.endswith((".", " ")) or len(name) > 100:
        raise R3VError(f'"{name}" can\'t be a branch name here (no / \\ : * ? " < > |, not ending in a dot)')
    return name


def looks_wip(message: str) -> bool:
    return bool(_WIP.search(mf.title(message)))


class BranchMixin:
    # --- branches ---

    def _branch_path(self, name: str) -> str:
        return os.path.join(self.dir, BRANCHES_DIR, name)

    def branch_heads(self) -> dict[str, str]:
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

    def set_branch_head(self, name: str, id: str) -> None:
        write_atomic(self._branch_path(name), (id + "\n").encode())

    def resolve_branch(self, name: str) -> str:
        heads = self.branch_heads()
        if name in heads:
            return name
        for k in heads:  # case aside
            if k.lower() == name.lower():
                return k
        raise NoBranch(name, closest_name(name, list(heads)))

    def create_branch(self, name: str, from_: str = "", switch: bool = True) -> str:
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

    def switch_branch(self, name: str, force: bool = False) -> dict:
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

    def archive_branch(self, name: str) -> None:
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

    def archived_branches(self) -> list[dict]:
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

    def unarchive_branch(self, name: str) -> None:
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

    def delete_branch(self, name: str) -> None:
        """Deletes an archived branch for good (its versions others don't
        have stay on this computer until cleaned up)."""
        p = os.path.join(self.dir, ARCHIVED_DIR, name)
        if not os.path.exists(p):
            if name in self.branch_heads():
                raise R3VError(f'archive branch "{name}" first (acm branch archive {name})')
            raise R3VError(f'no archived branch "{name}"')
        os.remove(p)

    # --- parking ---

    def _parked_path(self, branch: str, at: str) -> str:
        return os.path.join(self.dir, PARKED_DIR, _parked_file(branch, at))

    def parked_sets(self) -> list[dict]:
        """The parked sets, oldest first."""
        d = os.path.join(self.dir, PARKED_DIR)
        out = []
        for name in os.listdir(d) if os.path.isdir(d) else []:
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(d, name), "rb") as f:
                    p = json.loads(f.read())
            except (OSError, ValueError):
                continue
            if isinstance(p, dict) and p.get("version") and self.has_snapshot(p["version"]):
                p.setdefault("at", "")
                out.append(p)
        out.sort(key=lambda p: p.get("since", ""))
        return out

    def parked_at(self, branch: str, at: str) -> dict | None:
        return next((p for p in self.parked_sets() if p["branch"] == branch and p.get("at", "") == at), None)

    def _write_parked(self, p: dict) -> None:
        rec = {"version": p["version"], "base": p["base"], "branch": p["branch"]}
        if p.get("at"):
            rec["at"] = p["at"]
        rec.update({"files": p["files"], "bytes": p["bytes"], "since": p["since"]})
        write_atomic(self._parked_path(p["branch"], p.get("at", "")), (gojson.marshal_indent(rec) + "\n").encode())

    def drop_parked(self, p: dict) -> None:
        try:
            os.remove(self._parked_path(p["branch"], p.get("at", "")))
        except FileNotFoundError:
            pass

    def place(self) -> tuple[str, str]:
        """Where the project is: its branch, and the older version it's on
        ("" on the latest)."""
        return self.branch_name(), self.head() if self.on_older_version() else ""

    def park_changes(self) -> dict | None:
        """Keeps the uncommitted changes as a parked set at the place the
        project is (None when there are none)."""
        branch, at = self.place()
        only, self.only = self.only, None
        try:
            m, ix = self.working_manifest("Parked changes")
        except NothingToSnapshot:
            return None
        finally:
            self.only = only
        if self.parked_at(branch, at) is not None:
            raise ParkedHere()
        base = self.head()
        known = {f.path: f for f in (self.load(base).files if base else [])}
        hashes = {f.hash for f in known.values()}
        p = {"base": base, "branch": branch, "at": at, "files": 0, "bytes": 0, "since": now_rfc3339()}
        for f in m.files or []:
            k = known.pop(f.path, None)
            if k is None or k.hash != f.hash:
                p["files"] += 1
            if f.hash in hashes:
                continue
            hashes.add(f.hash)
            p["bytes"] += f.size
            if not self.store.has(f.hash):
                h, _ = self.store_file(self.abs(f.path))
                if h != f.hash:
                    raise R3VError(f"{f.path} changed while being parked: try again")
        p["files"] += len(known)  # deleted
        self.save(m)
        ix.save()
        p["version"] = m.id
        self._write_parked(p)
        return p

    def arriving(self, p: dict, target: Manifest) -> tuple[Manifest, bool, bool]:
        """The files to put in place for target with the set parked there
        brought back (merged with the versions since when made on another);
        waiting when that merge needs choices."""
        parked = self.load(p["version"])
        if p["base"] == target.id:
            return parked, False, False
        base = self.load(p["base"]) if p["base"] else Manifest(files=[])
        try:
            m, _ = self.merge_manifests(base, parked, target, MergeOptions("fail"))
        except MergeConflict:
            return target, False, True
        m.parents, m.message = [target.id], "Parked changes with the versions since merged in"
        self.save(m)
        return m, True, False

    def switch_keeping(self, target: Manifest, branch: str, at: str) -> tuple[dict, list[str]]:
        """Puts the project on target at the place (branch, at): the changes
        here parked and the place's own brought back."""
        self.tidy_parked()
        out: dict = {}
        files = target
        back = self.parked_at(branch, at)
        if back is not None:
            m, merged, waiting = self.arriving(back, target)
            if waiting:
                out["waiting"], back = back, None
            else:
                files, out["merged"] = m, merged
        parked = self.park_changes()
        out["parked"] = parked
        marker = target.id if parked is None else "work " + parked["version"]
        if back is not None:
            os.makedirs(os.path.join(self.dir, PARKED_DIR), exist_ok=True)
            with open(os.path.join(self.dir, PARKED_DIR, ARRIVED_FILE), "w") as f:
                f.write(_parked_file(back["branch"], back.get("at", "")) + " " + target.id + "\n")
        notes = self.put_files(files, target.id, marker)
        if back is not None:
            keep = [back["version"]] + ([files.id] if out.get("merged") else [])
            self.keep_work(*keep)
            out["restored"] = back
        return out, notes

    def arrived(self) -> None:
        """Finishes bringing a set back once the project is where it went:
        its record goes (its changes are in the folder)."""
        path = os.path.join(self.dir, PARKED_DIR, ARRIVED_FILE)
        try:
            with open(path) as f:
                # "<parked file> <version>": the file is named for the branch,
                # which may have spaces (R3V splits on all whitespace; its
                # branch names have none).
                name, _, version = f.read().strip().rpartition(" ")
        except OSError:
            return
        if name and version == self.head() and not self.unfinished_switch():
            try:
                os.remove(os.path.join(self.dir, PARKED_DIR, name))
            except FileNotFoundError:
                pass
        os.remove(path)

    def tidy_parked(self) -> None:
        """Finishes what a switch left: a set brought back whose record is
        still there, and a set parked here whose changes are still in the
        folder."""
        if self.unfinished_switch():
            return
        self.arrived()
        p = self.parked_at(*self.place())
        if p is None or p["base"] != self.head():
            return
        parked = self.load(p["version"])
        files = self.working_files(self.load_index())
        want = parked.file_map()
        if len(files) == len(parked.files or []) and all(want.get(f.path) and want[f.path].hash == f.hash
                                                          for f in files):
            self.drop_parked(p)

    def keep_work(self, *ids: str) -> None:
        """Keeps versions that stand for the uncommitted changes until other
        work is kept (parked sets' versions stay)."""
        keep = "\n".join(ids) + "\n"
        parked = {p["version"] for p in self.parked_sets()}
        path = os.path.join(self.dir, KEPT_WORK_FILE)
        try:
            with open(path) as f:
                for id in f.read().split():
                    if id not in keep and id not in parked:
                        try:
                            os.remove(self.snapshot_path(id))
                        except FileNotFoundError:
                            pass
        except OSError:
            pass
        with open(path, "w") as f:
            f.write(keep)

    def bring_parked(self, branch: str, at: str, opts: MergeOptions) -> list[str]:
        """Brings a parked set into the project where it is, merged with the
        files here (uncommitted changes and all). Its record goes."""
        p = self.parked_at(branch, at)
        if p is None:
            raise R3VError("nothing is parked there")
        self.tidy_parked()
        parked = self.load(p["version"])
        base = self.load(p["base"]) if p["base"] else Manifest(files=[])
        only, self.only = self.only, None
        keep: list[str] = []
        try:
            work, ix = self.working_manifest("Uncommitted work, kept while bringing parked changes")
            self.save(work)
            ix.save()
            keep.append(work.id)
        except NothingToSnapshot:
            work = self.load(self.head())
        finally:
            self.only = only
        try:
            merged, _ = self.merge_manifests(base, work, parked, opts)
        except MergeConflict:
            for id in keep:
                os.remove(self.snapshot_path(id))
            raise
        merged.parents, merged.message = [self.head()], "Uncommitted work with parked changes brought in"
        self.save(merged)
        notes = self.put_files(merged, self.head(), "work " + work.id)
        self.drop_parked(p)
        self.keep_work(*keep, merged.id)
        try:
            os.remove(self.snapshot_path(p["version"]))
        except FileNotFoundError:
            pass
        return notes

    def discard_parked(self, branch: str, at: str) -> None:
        p = self.parked_at(branch, at)
        if p is None:
            raise R3VError("nothing is parked there")
        self.drop_parked(p)
        try:
            os.remove(self.snapshot_path(p["version"]))
        except FileNotFoundError:
            pass

    # --- merging ---

    def merge_set(self, path: str, base_hash: str, ours_hash: str, theirs_hash: str,
                  opts: MergeOptions) -> tuple[FileEntry, list[str], list[ConflictItem]]:
        """One Live Set changed on both sides, merged track by track."""
        sets = []
        for h in (base_hash, ours_hash, theirs_hash):
            try:
                sets.append(LiveSet.from_gzip(self.read_object(h)))
            except Exception as e:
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

    def merge_text(self, path: str, base_hash: str, ours_hash: str, theirs_hash: str,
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
        h = self.store.put_bytes(merged)
        return FileEntry(path, h, len(merged)), log, []

    def merge_manifests(self, base: Manifest, ours: Manifest, theirs: Manifest,
                        opts: MergeOptions) -> tuple[Manifest, list[str]]:
        """3-way merges file lists; Live Sets changed on both sides merged track
        by track."""
        bf, of, tf = base.file_map(), ours.file_map(), theirs.file_map()
        log: list[str] = []

        def follow(moves, other: dict[str, FileEntry], who: str) -> None:
            for m in moves:
                e = other.get(m.from_)
                if e is not None and m.to not in other:
                    del other[m.from_]
                    other[m.to] = FileEntry(m.to, e.hash, e.size)
                    if e.hash != (bf.get(m.from_).hash if m.from_ in bf else ""):
                        log.append(f"{m.from_}: moved by {who} to {m.to}; the other side's changes follow it")
                e = bf.get(m.from_)
                if e is not None:
                    del bf[m.from_]
                    bf[m.to] = FileEntry(m.to, e.hash, e.size)

        ours_moves, theirs_moves = self.renames_between(base, ours), self.renames_between(base, theirs)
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
        for p in sorted(paths, key=lambda s: s.encode("utf-8", "surrogateescape")):
            b, o, t = bf.get(p, none), of.get(p, none), tf.get(p, none)
            if o.hash == t.hash or t.hash == b.hash:
                if o.hash:
                    files.append(o)
                continue
            if o.hash == b.hash:
                if t.hash:
                    files.append(t)
                    log.append("took theirs: " + p)
                else:
                    log.append("deleted (theirs): " + p)
                continue
            # Changed on both sides.
            if p in opts.resolved:
                h = self.store.put_bytes(opts.resolved[p])
                files.append(FileEntry(p, h, len(opts.resolved[p])))
                log.append(p + ": changed on both sides -> as given")
                continue
            if is_set(p) and b.hash and o.hash and t.hash:
                entry, set_log, set_conflicts = self.merge_set(p, b.hash, o.hash, t.hash, opts)
                log += set_log
                conflicts += set_conflicts
                files.append(entry)
                continue
            if b.hash and o.hash and t.hash and self.rules().handler(p).merge != "ableton-set":
                entry, text_log, hunks = self.merge_text(p, b.hash, o.hash, t.hash, opts)
                if entry is not None:
                    files.append(entry)
                    log.append(p + ": changed on both sides -> merged")
                    log += text_log
                    continue
                if hunks:  # decided hunk by hunk: the file stays out until all are
                    conflicts += hunks
                    continue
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
        m = Manifest(version=mf.FORMAT, parents=[ours.id, theirs.id], author=author, author_id=author_id,
                     time=now_rfc3339(), message="Merge versions", files=files)
        ext: dict[str, FileEntry] = {}
        for e in (theirs.external or []) + (ours.external or []):
            ext[e.path] = e  # ours wins
        m.external = sorted(ext.values(), key=lambda e: e.path.encode("utf-8", "surrogateescape")) or None
        m.packs = sorted(set(ours.packs or []) | set(theirs.packs or [])) or None
        m.missing = sorted(set(ours.missing or []) | set(theirs.missing or [])) or None
        return m, log

    def merge_with(self, ours: str, theirs: str, opts: MergeOptions, message: str) -> tuple[Manifest, list[str]]:
        """A merge version of ours and theirs (saved, not checked out)."""
        base_id = self.merge_base(ours, theirs)
        o, t = self.load(ours), self.load(theirs)
        b = self.load(base_id) if base_id else Manifest(files=[])
        self.ensure_hashes([f.hash for m in (b, o, t) for f in m.files or [] if is_set(f.path)])
        m, log = self.merge_manifests(b, o, t, opts)
        m.message = message
        self.save(m)
        return m, log

    def incoming(self, head: str, target: str) -> list[Manifest]:
        """The versions reachable from target and not from head, newest
        first."""
        have = self.ancestors(head) if head else set()
        out = [self.header(id) for id in self.ancestors(target) if id not in have]
        out.sort(key=lambda m: m.time, reverse=True)
        return out

    def merge_message(self, name: str, target: str) -> str:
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

    def merge_branch(self, name: str, message: str, opts: MergeOptions) -> dict:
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

    def merge_keeping_work(self, head: str, target: str, opts: MergeOptions, message: str,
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

    def dirty_paths(self, changes: list[Change]) -> tuple[set[str], set[str]]:
        """The paths uncommitted changes are in, and of those the Live Sets
        that are merged with what comes (not refused)."""
        dirty = {c.path for c in changes} | {c.from_ for c in changes if c.from_}
        sets = {c.path for c in changes if c.status == "modified" and is_set(c.path)
                and self.rules().handler(c.path).merge == "ableton-set"}
        return dirty, sets

    def put_keeping_work(self, base: Manifest, result: Manifest, changes: list[Change],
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
        only, self.only = self.only, None
        try:
            work, ix = self.working_manifest(f"Uncommitted work, kept while {doing}")
        finally:
            self.only = only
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

    def preview_merge(self, name: str) -> dict:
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
        return out


def _parked_file(branch: str, at: str) -> str:
    return f"{branch}.json" if not at else f"{branch}@{at}.json"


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
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]
