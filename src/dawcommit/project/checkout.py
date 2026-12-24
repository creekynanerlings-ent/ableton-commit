"""Putting a version's files in place: checkout, goto, export, discard, and
relinking samples for this computer.

Ported from R3V internal/project (checkout.go, goto.go, files.go).
"""

from __future__ import annotations

import os
import re
import shutil
from typing import TYPE_CHECKING, Callable

from ..als.als import LiveSet
from ..als.xmltree import Node
from ..store.manifest import FileEntry, Manifest
from ..store.store import remove as store_remove
from .index import Index
from .repo import META_DIR, Change, Dirty, FilesInUse, R3VError, is_set, short

if TYPE_CHECKING:  # (each mixin's self: the Repo they make up, __init__.py)
    from . import Repo

# Where "just save" backups go, in the project (left out of versions).
BACKUP_DIR = "vc-backups"

# What a backup leaves free on the disk, beyond what it writes: a disk
# filled up makes a synced folder (Google Drive, iCloud) put files online
# only, and Live then can't open the samples.
HEADROOM = 1 << 30


def _size(n: int) -> str:
    """A byte count for people: "450 MB", "3.4 GB"."""
    if n >= 1 << 30:
        return f"{n / (1 << 30):.1f} GB"
    return f"{max(1, round(n / (1 << 20)))} MB"


def free_space(folder: str) -> int:
    """Bytes free on the disk a folder is (or would be) on: its nearest
    existing parent's."""
    p = os.path.abspath(folder)
    while not os.path.exists(p):
        up = os.path.dirname(p)
        if up == p:
            break
        p = up
    return shutil.disk_usage(p).free


def check_space(folder: str, needed: int) -> None:
    """Refuses a backup the disk can't hold with HEADROOM to spare.

    Raises:
        R3VError: Not enough free space; the message says how much.
    """
    free = free_space(folder)
    if free < needed + HEADROOM:
        raise R3VError(f"not enough disk space for this backup: it needs {_size(needed)} and "
                       f"{_size(HEADROOM)} must stay free; {_size(free)} is free")


def relink_set(path: str, fix: Callable[[Node], tuple[bool, str]], devices: bool = False) -> tuple[bool, list[str]]:
    """Runs fix on each sample reference of the set at path, and saves the
    set if one changed: whether it did, and fix's notes. SampleRefs, and
    with devices also the files Max for Live devices use (the device's own
    .amxd, MxPatchRef, and files dropped into it, MxDFullFileDrop), as a
    backup needs. Other FileRefs (preset or device sources) record paths on
    the content author's computer, and stay as they are. (R3V's checkout
    relinks SampleRefs only: devices is for backups.)"""
    s = LiveSet.load(path)
    changed, notes = False, []
    for fr in _file_refs(s.root, devices):
        c, note = fix(fr)
        changed = c or changed
        if note:
            notes.append(note)
    if changed:
        s.save(path)
    return changed, notes


def _file_refs(root: Node, devices: bool) -> list[Node]:
    """The FileRefs relink_set fixes, each once, in document order."""
    refs = [fr for sr in root.iter("SampleRef") if (fr := sr.child("FileRef")) is not None]
    if devices:
        seen = {id(fr) for fr in refs}
        for tag in ("MxPatchRef", "MxDFullFileDrop"):
            for holder in root.iter(tag):
                # (a drop holds a FileRef in a FileRef: the inner one has the path)
                for fr in holder.iter("FileRef"):
                    if fr.child("Path") is not None and id(fr) not in seen:
                        seen.add(id(fr))
                        refs.append(fr)
    return refs


def _export_bytes(m: Manifest) -> int:
    """What exporting a version copies: its files and its samples from outside the project."""
    return sum(f.size for f in m.files or []) + sum(e.size for e in m.external or [])


def _set_value(n: Node | None, v: str) -> bool:
    """Sets a Value attribute: whether it changed (False when n is absent)."""
    if n is None or n.attr("Value") == v:
        return False
    n.set("Value", v)
    return True


def _safe(name: str) -> str:
    """A branch name fit for a file name."""
    return re.sub(r'[\\/:*?"<>|]', "-", name)


SWITCHING_FILE = "switching"
EXTERNAL_DIR = "external"

# A temporary file written beside a file put in place, left when a copy
# stopped (".r3v-" and digits; write_atomic's and copy_atomic's).
_LEFTOVER = re.compile(r"^\.r3v-[^/\\]+$")


class CheckoutMixin:
    """The Repo's checkout: writing a version's files, relinking samples, and exporting."""
    def checkout(self: Repo, ref: str, force: bool) -> tuple[Manifest, list[str]]:
        """Makes the working files match version ref, relinking samples for
        this computer. Unless force, refuses to overwrite changes not
        committed."""
        id = self.resolve(ref)
        m = self.load(id)
        if not force:
            changes = self.status()
            if changes:
                raise Dirty(f"{len(changes)} file(s); commit them or use --force")
        return m, self.put_files(m, id, id)

    def put_files(self: Repo, m: Manifest, head: str, switching: str) -> list[str]:
        """Makes the working files those of m, relinking samples, then puts the
        project on version head. switching is what unfinished_switch tells
        until it's done: the version m is, or "work <id>"."""
        ix = self.load_index()
        working = self.working_files(ix)
        if self.in_use:
            raise FilesInUse(list(self.in_use))
        have = {f.path: f.hash for f in working}
        # Files the version's rules leave out stay on disk.
        target = self.profile_of(m)
        want = m.file_map()
        # contents to write, fetched first (before anything changes)
        need = [f.hash for f in m.files or [] if have.get(f.path) != f.hash]
        self.ensure_hashes(need)
        # From here until the file is removed, a stop half-way is noticed and put
        # right next time (see recover_switch).
        with open(os.path.join(self.dir, SWITCHING_FILE), "w") as fh:
            fh.write(switching + "\n")
        # Content whose only copy here is a file about to be overwritten is
        # kept in .r3v first.
        overwritten = {self.abs(f.path) for f in m.files or [] if f.path in have and have[f.path] != f.hash}
        for f in m.files or []:
            if have.get(f.path) != f.hash and not self.store.has(f.hash):
                src = self.local_copy(f.hash)
                if src in overwritten:
                    self.store.put_file(src)
        # A file the version has elsewhere (moved) goes there instead.
        moved_to: dict[str, str] = {}
        for f in m.files or []:
            if f.hash not in moved_to and have.get(f.path) != f.hash:
                moved_to[f.hash] = f.path
        # Removed files go first: on Windows a file renamed only in case is
        # the same file, and removing the old name after writing the new one
        # would remove it.
        for p in sorted(have):
            if p in want or target.ignored(p, False):
                continue
            h = have[p]
            dst = moved_to.get(h, "")
            # moved, when it isn't stored (else it's written there from storage)
            if dst and not self.store.has(h) and self.move_file(p, dst):
                del moved_to[h]
                have[dst] = h
                ix.forget(p)
                ix.record(self.abs(dst), dst, h, want[dst].size)
                continue
            try:
                store_remove(self.abs(p))
            except FileNotFoundError:
                pass
            self.remove_empty_folders(p)
            ix.forget(p)
        for f in m.files or []:
            if have.get(f.path) == f.hash:
                continue
            try:
                self.export_object(f.hash, self.abs(f.path))  # write what's new or changed
            except OSError as e:
                raise R3VError(f"{f.path}: {e}") from None
            ix.record(self.abs(f.path), f.path, f.hash, f.size)
        self.forget_profile()  # the version may have brought another .r3v.yaml
        notes = self.relink(m, ix)
        self.set_head(head)
        ix.save()
        try:
            os.remove(os.path.join(self.dir, SWITCHING_FILE))
        except FileNotFoundError:
            pass
        return notes

    def profile_of(self: Repo, m: Manifest):
        """The rules of version m (its .r3v.yaml), for what stays on disk."""
        from .rules import FILE_NAME, Profile, ProfileError

        f = m.file_map().get(FILE_NAME)
        if f is None:
            return Profile.detect(self.root)
        try:
            return Profile.parse(self.read_object(f.hash), self.root)
        except (ProfileError, R3VError, OSError):
            return self.rules()

    def move_file(self: Repo, frm: str, to: str) -> bool:
        """Moves a working file inside the project, removing folders it leaves empty.

        Args:
            frm: Where it is (project-relative).
            to: Where it goes.

        Returns:
            False when something else is there already or the move failed.
        """
        dst = self.abs(to)
        if os.path.exists(dst) and os.path.normcase(self.abs(frm)) != os.path.normcase(dst):
            return False  # something is there already
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.rename(self.abs(frm), dst)
        except OSError:
            return False
        self.remove_empty_folders(frm)
        return True

    def remove_empty_folders(self: Repo, path: str) -> None:
        """Removes the folders a removed file leaves empty, up to the
        project's."""
        d = os.path.dirname(self.abs(path))
        while d != self.root and d.startswith(self.root):
            try:
                os.rmdir(d)
            except OSError:  # not empty
                return
            d = os.path.dirname(d)

    # --- switches that stopped half-way ---

    def unfinished_switch(self: Repo) -> str:
        """The version a checkout was putting in place when it stopped (""
        when none)."""
        p = os.path.join(self.dir, SWITCHING_FILE)
        try:
            with open(p) as fh:
                id = fh.read().strip()
        except OSError:
            return ""
        if id.startswith("work "):
            if self.has_snapshot(id[5:]):
                return id
            id = ""
        if not id or id == self.head() or not self.has_snapshot(id):
            try:
                os.remove(p)
            except FileNotFoundError:
                pass
            return ""
        return id

    def recover_switch(self: Repo) -> list[str]:
        """Puts the files back as the version the project is on, after a
        switch that stopped half-way."""
        id = self.unfinished_switch()
        if not id:
            return []
        self.remove_leftovers()
        if id.startswith("work "):
            work = self.load(id[5:])
            notes = self.put_files(work, self.head(), id)
            p = self.parked_at(*self.place())
            if p is not None and p["version"] == work.id:
                self.drop_parked(p)
            self.arrived()
            return notes
        h = self.head()
        _, notes = self.checkout(h or id, True)
        self.arrived()
        return notes

    def changed_since_switch(self: Repo) -> list[str]:
        """Files that changed after a switch stopped half-way: neither as the
        switch found them, nor as it was putting them, nor kept by R3V."""
        id = self.unfinished_switch()
        if not id:
            return []
        known: dict[str, set[str]] = {}
        for ref in (id[5:] if id.startswith("work ") else id, self.head()):
            if ref:
                for f in self.load(ref).files or []:
                    known.setdefault(f.path, set()).add(f.hash)
        working = self.working_files(self.load_index())
        return [f.path for f in working if f.hash and f.hash not in known.get(f.path, set())
                and not self.store.has(f.hash)]

    def remove_leftovers(self: Repo) -> None:
        """Removes the temporary ``.r3v-*`` files an interrupted write left in the project."""
        for d, dirs, files in os.walk(self.root):
            if META_DIR in dirs:
                dirs.remove(META_DIR)
            for name in files:
                if _LEFTOVER.match(name) and not name.endswith(".json"):
                    try:
                        os.remove(os.path.join(d, name))
                    except OSError:
                        pass

    # --- relinking samples ---

    def relink(self: Repo, m: Manifest, ix: Index) -> list[str]:
        """Rewrites sample paths in the checked-out sets so they resolve on
        this computer. A rewritten set keeps mapping to its version's object
        through the index."""
        external = {e.path: e for e in m.external or []}
        notes = []
        for f in m.files or []:
            if not is_set(f.path):
                continue
            abs = self.abs(f.path)
            changed, said = relink_set(abs, lambda fr: self.relink_ref(fr, external))
            notes += [f"{f.path}: {n}" for n in said]
            if changed:
                ix.record(abs, f.path, f.hash, f.size)
        return notes

    def relink_ref(self: Repo, fr: Node, external: dict[str, FileEntry]) -> tuple[bool, str]:
        """Points a sample reference (a FileRef) at the sample on this computer.

        A project-relative reference is pointed at this project; a sample outside
        the project that isn't here is put in ``.r3v/external``; a pack's sample is
        left as it is.

        Args:
            fr: The FileRef element; changed in place.
            external: The version's samples outside the project, by original path.

        Returns:
            Whether the reference changed, and a note for people ("" when none):
            where it now points, or which sample is missing.
        """
        path_node = fr.child("Path")
        if path_node is None or fr.val("LivePackName", ""):
            return False, ""
        orig = path_node.attr("Value")
        rel = fr.val("RelativePath", "")
        e = self.kept_copy_of(orig, rel, external)
        cached = e is not None
        if not cached and fr.val("RelativePathType", "") == "3" and rel:
            # Project-relative: the absolute path points at this computer's
            # project. Routine, so no note.
            local = self.abs(rel).replace(os.sep, "/")
            if local == orig:
                return False, ""
            path_node.set("Value", local)
            return True, ""
        if not orig:
            return False, ""
        if os.path.exists(orig.replace("/", os.sep)) and not cached:
            return False, ""  # here too
        if e is None:
            e = external.get(orig)
        if e is None:
            return False, "missing sample " + orig
        target = e.path.replace("/", os.sep)
        if not os.path.exists(target):
            target = self.external_cache_path(e)
            if not os.path.exists(target):
                self.ensure_hashes([e.hash])
                self.export_object(e.hash, target)
        if not self.point_at(fr, target):
            return False, ""
        return True, f"{orig} -> {target.replace(os.sep, '/')}"

    def point_at(self: Repo, fr: Node, abs: str, root: str = "", project_relative: bool = False) -> bool:
        """Sets a FileRef's absolute path and its path relative to root (this
        project's by default). project_relative also marks it as relative to
        the project, as Live's Collect All and Save does. Whether it changed."""
        changed = _set_value(fr.child("Path"), abs.replace(os.sep, "/"))
        try:
            rel = os.path.relpath(abs, root or self.root).replace(os.sep, "/")
            changed = _set_value(fr.child("RelativePath"), rel) or changed
        except ValueError:  # another drive
            pass
        if project_relative:
            changed = _set_value(fr.child("RelativePathType"), "3") or changed
        return changed

    def kept_copy_of(self: Repo, orig: str, rel: str, external: dict[str, FileEntry]) -> FileEntry | None:
        """The sample kept with the versions that a reference already points
        at (its copy in .r3v/external, by the full or the relative path)."""
        return self.external_by_cache_path(orig, external) or self.external_by_cache_path("/" + rel, external)

    def external_cache_path(self: Repo, e: FileEntry) -> str:
        """Where an external sample is put here: .r3v/external/<hash>/<name>."""
        return os.path.join(self.dir, EXTERNAL_DIR, e.hash, e.path.rsplit("/", 1)[-1])

    def external_by_cache_path(self: Repo, p: str, external: dict[str, FileEntry]) -> FileEntry | None:
        """The external sample a path in a ``.r3v/external`` folder is a copy of.

        Args:
            p: The path.
            external: The version's external samples.

        Returns:
            The entry with that hash, or None.
        """
        h = self.cache_hash(p)
        if not h:
            return None
        return next((e for e in external.values() if e.hash == h), None)

    # --- goto, export ---

    def goto(self: Repo, ref: str, discard: bool) -> tuple[Manifest, list[str], dict | None]:
        """Puts the project folder in the state of a version ("latest" for the
        newest). Newer versions are kept: tip remembers where the branch is.
        Uncommitted changes are parked (unless discard: then they go)."""
        latest = self.latest()
        if ref == "latest":
            ref = latest
        id = self.resolve(ref)
        m = self.load(id)
        self.ensure_hashes(m.objects())
        park = None
        if not discard:
            park, notes = self.switch_keeping(m, self.branch_name(), "" if id == latest else id)
        else:
            m, notes = self.checkout(id, True)
        self.config.tip = "" if id == latest else latest
        self.save_config()
        self.arrived()
        return m, notes, park

    def resolve_version_or_branch(self: Repo, ref: str) -> tuple[str, str]:
        """A version id and the branch to name it by, from a branch's name
        (its latest version) or a version ref."""
        heads = self.branch_heads()
        for k, head in heads.items():
            if k.lower() == ref.lower() and head:
                return head, k
        id = self.resolve(ref)
        return id, self.load(id).branch or self.branch_name()

    def backup_sets(self: Repo, ref: str) -> tuple[Manifest, list[str]]:
        """Writes a version's sets, just the .als files, into the project's
        vc-backups folder (left out of versions) as
        "Song (main, 3f9c2a1b44, 2026-12-21).als", with their samples
        pointing where they are on this computer. Returns the paths written."""
        id, branch = self.resolve_version_or_branch(ref)
        m = self.load(id)
        sets = [f for f in m.files or [] if is_set(f.path)]
        if not sets:
            raise R3VError(f"version {short(id)} has no Live Set")
        self.ensure_hashes([f.hash for f in sets])
        folder = os.path.join(self.root, BACKUP_DIR)
        check_space(folder, sum(f.size for f in sets))
        external = {e.path: e for e in m.external or []}
        written = []
        for f in sets:
            stem = os.path.splitext(f.path.rsplit("/", 1)[-1])[0]
            name = f"{stem} ({_safe(branch)}, {short(id)}, {m.time[:10]})"
            target, n = os.path.join(folder, name + ".als"), 1
            while os.path.exists(target):
                n += 1
                target = os.path.join(folder, f"{name} {n}.als")
            self.export_object(f.hash, target)
            relink_set(target, lambda fr: self.relink_ref(fr, external), devices=True)
            written.append(target)
        return m, written

    def export_name(self: Repo, m: Manifest) -> str:
        """The default folder name for an exported version:
        "Night Drive (2026-09-28, 3f9c2a1b) Project"."""
        name = self.config.name or os.path.basename(self.root).removesuffix(" Project")
        return f"{name} ({m.time[:10]}, {short(m.id)[:8]}) Project"

    def export_size(self: Repo, ref: str) -> dict:
        """What exporting a version (a backup with every sample) copies: its
        files and the samples from outside the project it stored, and the
        bytes free where it would go."""
        id, _ = self.resolve_version_or_branch(ref)
        m = self.load(id)
        return {"version": id, "files": len(m.files or []), "samples": len(m.external or []),
                "bytes": _export_bytes(m), "free": free_space(self.export_folder(m))}

    def export_folder(self: Repo, m: Manifest) -> str:
        """Where a backup with every sample goes: next to the project, named
        by export_name, with " 2", " 3"... when that is taken."""
        beside = os.path.dirname(self.root)
        name = self.export_name(m)
        target, n = os.path.join(beside, name), 1
        while os.path.exists(target) and (not os.path.isdir(target) or os.listdir(target)):
            n += 1
            base = name.removesuffix(" Project")
            target = os.path.join(beside, f"{base} {n} Project" if base != name else f"{name} {n}")
        return target

    def export(self: Repo, ref: str, dir: str, progress: Callable[[int], None] | None = None) -> Manifest:
        """Writes a version as a separate Ableton project in dir (absent or
        empty). Samples from outside the project are copied into
        Samples/Imported and the sets point at them. progress gets the bytes
        copied so far after each file; it may raise to stop."""
        id = self.resolve(ref)
        m = self.load(id)
        if os.path.isdir(dir) and os.listdir(dir):
            raise R3VError(f"{dir} is not empty")
        self.ensure_hashes(m.objects())
        check_space(dir, _export_bytes(m))
        done = [0]

        def copied(n: int) -> None:
            done[0] += n
            if progress:
                progress(done[0])

        for f in m.files or []:
            self.export_object(f.hash, os.path.join(dir, *f.path.split("/")))
            copied(f.size)
        external = {e.path: e for e in m.external or []}
        imported: dict[str, str] = {}
        for f in m.files or []:
            if is_set(f.path):
                self._relink_export(os.path.join(dir, *f.path.split("/")), dir, external, imported, copied)
        return m

    def _relink_export(self: Repo, abs: str, dir: str, external: dict[str, FileEntry], imported: dict[str, str],
                       copied: Callable[[int], None] = lambda n: None) -> None:
        """Points the samples of a set in an exported project (dir) at their
        copies in it, as Live's Collect All and Save: in the project they
        stay where they are; from elsewhere they are copied into
        Samples/Imported (once each, by content or path: imported)."""
        into = os.path.join(dir, "Samples", "Imported")

        def collect(fr: Node) -> tuple[bool, str]:
            path_node = fr.child("Path")
            if path_node is None or fr.val("LivePackName", ""):
                return False, ""
            orig = path_node.attr("Value")
            rel = fr.val("RelativePath", "")
            e = self.kept_copy_of(orig, rel, external)
            if e is None and fr.val("RelativePathType", "") == "3" and rel:  # in the project: exported with it
                return self.point_at(fr, os.path.join(dir, *rel.split("/")), dir), ""
            e = e or external.get(orig)
            if e is not None:  # kept with the version
                target = imported.get(e.hash)
                if target is None:
                    target = imported[e.hash] = self._free_name(into, e.path.rsplit("/", 1)[-1])
                    self.export_object(e.hash, target)
                    copied(e.size)
            elif orig and os.path.isfile(orig.replace("/", os.sep)) and not self._inside(orig):
                # Not kept with the version, but here: copied from where it is
                # (one gone stays as it was).
                target = imported.get(orig)
                if target is None:
                    target = imported[orig] = self._free_name(into, orig.rsplit("/", 1)[-1])
                    os.makedirs(into, exist_ok=True)
                    shutil.copy2(orig.replace("/", os.sep), target)
                    copied(os.path.getsize(target))
            else:
                return False, ""
            return self.point_at(fr, target, dir, project_relative=True), ""

        relink_set(abs, collect, devices=True)

    def _inside(self: Repo, abs_path: str) -> bool:
        """Whether a sample's path is in this project (exported with it)."""
        root = os.path.realpath(self.root)
        p = os.path.realpath(abs_path.replace("/", os.sep))
        return p == root or p.startswith(root + os.sep)

    @staticmethod
    def _free_name(folder: str, name: str) -> str:
        """A path in a folder for a file name that isn't taken (``name 2.ext``, ``name 3.ext``, ...)."""
        target, n = os.path.join(folder, name), 1
        stem, ext = os.path.splitext(name)
        while os.path.exists(target):
            n += 1
            target = os.path.join(folder, f"{stem} {n}{ext}")
        return target

    # --- discarding ---

    def restore_file(self: Repo, path: str, version: str = "", source: str = "") -> None:
        """Puts one file back as it is in a version ("" for the version the
        project is on); one the version doesn't have is removed."""
        source = source or path
        version = version or self.head()
        if not version:
            raise R3VError("no version yet")
        m = self.load(self.resolve(version))
        f = m.file_map().get(source)
        if f is None:
            try:
                store_remove(self.abs(path))
            except FileNotFoundError:
                pass
            self.remove_empty_folders(path)
            return
        f = FileEntry(path, f.hash, f.size)
        self.ensure_hashes([f.hash])
        self.export_object(f.hash, self.abs(path))
        ix = self.load_index()
        ix.record(self.abs(path), f.path, f.hash, f.size)
        if is_set(path):
            one = Manifest(files=[f], external=m.external)
            self.relink(one, ix)
        ix.save()

    def discard_changes(self: Repo, changes: list[Change]) -> None:
        """Puts the files of changes back as they are in the version the
        project is on: an added file is removed, a moved one goes back."""
        for c in changes:
            self.restore_file(c.path)
            if c.from_:
                self.restore_file(c.from_)


class HistoryMixin:
    """The Repo's history: keeping an older version, what versions changed, and a file's history."""
    def keep_this_version(self: Repo, message: str) -> Manifest:
        """Continues from the older version the project is on: its content
        (with any changes made since) becomes a new version on top of the
        latest one. Nothing in the history is lost."""
        if not self.on_older_version():
            raise R3VError("the project is already on its latest version")
        self.guard_switch()
        self.set_head(self.config.tip)
        self.config.tip = ""
        self.save_config()
        return self.snapshot(message)

    def version_changes(self: Repo, ref: str) -> list[Change]:
        """What version ref changed against its first parent, moves paired."""
        m = self.load(self.resolve(ref))
        parent = self.load(m.parents[0]) if m.parents else Manifest(files=[])
        return self.changes_between(parent, m)

    def changes_between(self: Repo, a: Manifest, b: Manifest) -> list[Change]:
        """What changed between two versions, file by file.

        Args:
            a: The older version.
            b: The newer version.

        Returns:
            The changes (added, modified, deleted, renamed), sorted by path.
        """
        af, bf = a.file_map(), b.file_map()
        out = []
        for p in sorted(set(af) | set(bf), key=lambda s: s.encode("utf-8", "surrogateescape")):
            if p not in af:
                out.append(Change(p, "added"))
            elif p not in bf:
                out.append(Change(p, "deleted"))
            elif af[p].hash != bf[p].hash:
                out.append(Change(p, "modified"))
        moves = {m.to: m for m in self.renames_between(a, b)}
        gone = {m.from_ for m in moves.values()}
        res = []
        for c in out:
            if c.status == "deleted" and c.path in gone:
                continue
            if c.status == "added" and c.path in moves:
                m = moves[c.path]
                c = Change(c.path, "renamed", from_=m.from_, edited=not m.same)
            res.append(c)
        return res

    def file_history(self: Repo, path: str) -> list[dict]:
        """The versions of the current branch (newest first) that added,
        changed, moved or deleted path, following it back through moves."""
        hashes: dict[tuple[str, str], str] = {}

        def hash_in(id: str, p: str) -> str:
            k = (id, p)
            if k not in hashes:
                f = self.load(id).file_map().get(p)
                hashes[k] = f.hash if f else ""
            return hashes[k]

        out = []
        for m in self.log():
            cur = hash_in(m.id, path)
            prev = hash_in(m.parents[0], path) if m.parents else ""
            if cur == prev:
                continue
            if not prev and m.parents:
                full, parent = self.load(m.id), self.load(m.parents[0])
                frm = next((mv.from_ for mv in self.renames_between(parent, full) if mv.to == path), "")
                if frm:
                    out.append({"version": m, "status": "renamed", "hash": cur, "path": path, "from": frm})
                    path = frm
                    continue
                out.append({"version": m, "status": "added", "hash": cur, "path": path})
            elif not prev:
                out.append({"version": m, "status": "added", "hash": cur, "path": path})
            elif not cur:
                out.append({"version": m, "status": "deleted", "hash": "", "path": path})
            else:
                out.append({"version": m, "status": "modified", "hash": cur, "path": path})
        return out
