"""Committing: the working files recorded as a new version.

Ported from R3V internal/project (snapshot.go).
"""

from __future__ import annotations

import concurrent.futures
import os
from typing import TYPE_CHECKING

from ..als.als import LiveSet
from ..store import manifest as mf
from ..store.manifest import FileEntry, Manifest
from . import settle
from .index import Index
from .repo import HASH_WORKERS, META_DIR, NothingToSnapshot, R3VError, SwitchUnfinished, from_slash, is_set, now_rfc3339

if TYPE_CHECKING:  # (each mixin's self: the Repo they make up, __init__.py)
    from . import Repo


class SetsStillChanging(R3VError):
    """A set of the project kept changing (Live still saving it) for too long to commit."""
    code = "project_busy"

    def __init__(self) -> None:
        super().__init__("Live is still saving this project's sets: try again in a moment")


class CommitMixin:
    """The Repo's committing: hashing and storing the working files as a new version."""

    # A commit first waits until the project's sets have stayed the same this
    # long (Live, or a synced folder, may still be writing one), for at most
    # SETTLE_TIMEOUT seconds. Class attributes: the tests set 0.
    SETTLE_QUIET = 1.0
    SETTLE_TIMEOUT = 20.0

    # --- committing ---

    def guard_switch(self: Repo) -> None:
        """Refuses to go on while a switch is left half-way.

        Raises:
            SwitchUnfinished: One is.
        """
        if self.unfinished_switch():
            raise SwitchUnfinished()

    def snapshot(self: Repo, message: str) -> Manifest:
        """Records the working files as a new version on top of HEAD, once
        Live has finished writing the project's sets.

        Raises:
            SetsStillChanging: A set kept changing for SETTLE_TIMEOUT seconds.
        """
        self.guard_switch()
        self.guard_latest()
        if not settle.wait_still(self.root, self.SETTLE_QUIET, self.SETTLE_TIMEOUT):
            raise SetsStillChanging()
        m, ix = self.working_manifest(message)
        self.save(m)
        self.set_head(m.id)
        ix.save()
        self.set_branch_head(self.branch_name(), m.id)
        return m

    def working_manifest(self: Repo, message: str) -> tuple[Manifest, Index]:
        """The working files as a version after HEAD (not saved): their
        contents kept in the store. NothingToSnapshot when they are as HEAD
        has them."""
        self.check_profile()
        ix = self.load_index()
        files = self.working_files(ix)
        prev = None
        known: set[str] = set()
        head = self.head()
        if head:
            prev = self.load(head)
            known = {f.hash for f in prev.files or []}
        working = files
        if self.only is not None:
            files, working = only_changes((prev.files or []) if prev else [], files, self.only)
        to_store = [f for f in files if f.hash not in known and not self.store.has(f.hash)]
        rehashed: dict[str, FileEntry] = {}
        if to_store:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(HASH_WORKERS, len(to_store))) as pool:
                for f, (h, n) in zip(to_store, pool.map(lambda f: self.store_file(self.abs(f.path)), to_store), strict=True):
                    rehashed[f.path] = FileEntry(f.path, h, n)
        for lst in (files, working):
            for i, f in enumerate(lst):
                e = rehashed.get(f.path)
                if e is not None and e.hash != f.hash:  # changed while being read: as stored
                    lst[i] = e
                    ix.record(self.abs(e.path), e.path, e.hash, 0)
        external, packs, missing = self.sample_refs(working)
        if self.only is not None and prev is not None:  # the sets not committed keep theirs
            external, packs, missing = keep_refs(prev, external, packs, missing)
        author_id, author = self.identity()
        m = Manifest(version=mf.FORMAT, parents=[], author=author, author_id=author_id, time=now_rfc3339(),
                     message=message, files=files, external=external, packs=packs, missing=missing)
        if prev is not None:
            if prev.files == m.files and (prev.external or []) == (m.external or []):
                raise NothingToSnapshot()
            m.parents = [head]
        return m, ix

    def sample_refs(self: Repo, files: list[FileEntry]) -> tuple[list[FileEntry], list[str], list[str]]:
        """The samples the sets among files use: from outside the project
        (stored with the version), in Live packs, missing."""
        seen_ext: set[str] = set()
        seen_pack: set[str] = set()
        seen_missing: set[str] = set()
        external: list[FileEntry] = []
        packs: list[str] = []
        missing: list[str] = []
        for f in files:
            if not is_set(f.path):
                continue
            s = LiveSet.load(self.abs(f.path))
            for ref in s.sample_refs():
                h = self.cache_hash(ref.path)  # the set points at a copy in .r3v/external (this computer's or someone's)
                if h:
                    # Relinked into an external cache: kept external under its
                    # original key (every original that maps to it).
                    for orig in self.original_externals(h, ref.path):
                        if orig.path not in seen_ext:
                            seen_ext.add(orig.path)
                            external.append(orig)
                    continue
                if ref.pack:
                    if ref.pack not in seen_pack:
                        seen_pack.add(ref.pack)
                        packs.append(ref.pack)
                elif ref.relative_path_type == "3":
                    # Project-relative: covered by the file scan when present.
                    if not os.path.exists(self.abs(ref.relative_path)) and ref.relative_path not in seen_missing:
                        seen_missing.add(ref.relative_path)
                        missing.append(ref.relative_path)
                elif ref.path:
                    if self.in_project(ref.path) or ref.path in seen_ext:  # in the project: the file scan stores it
                        continue
                    local = from_slash(ref.path)
                    if not os.path.isfile(local):
                        if ref.path not in seen_missing:
                            seen_missing.add(ref.path)
                            missing.append(ref.path)
                        continue
                    seen_ext.add(ref.path)
                    h, n = self.store.put_file(local)  # a sample elsewhere on this computer: stored with the version
                    external.append(FileEntry(ref.path, h, n))
        key = lambda s: s.encode("utf-8", "surrogateescape")  # noqa: E731
        external.sort(key=lambda e: key(e.path))
        packs.sort(key=key)
        missing.sort(key=key)
        return external, packs, missing

    def original_externals(self: Repo, hash: str, fallback: str) -> list[FileEntry]:
        """Where a sample outside the project came from, for the new version's record.

        Args:
            hash: The sample's hash.
            fallback: Its path, when the current version doesn't know it.

        Returns:
            The current version's entries with that hash, else one at ``fallback``.
        """
        out = []
        if self.head():
            out = [e for e in self.load(self.head()).external or [] if e.hash == hash]
        if not out:
            size = 0
            p = self.local_copy(hash)
            if p:
                size = os.path.getsize(p)
            out = [FileEntry(fallback, hash, size)]
        return out

    def in_project(self: Repo, path: str) -> bool:
        """Whether a path is in the project folder (False on another drive)."""
        p = os.path.abspath(from_slash(path))
        try:
            rel = os.path.relpath(p, self.root)
        except ValueError:  # another drive (Windows)
            return False
        return not rel.startswith("..") and not os.path.isabs(rel)

    def cache_hash(self: Repo, p: str) -> str:
        """The object hash when p points into an external cache, this
        computer's or a collaborator's (".../.r3v/external/<hash>/<name>");
        "" otherwise."""
        marker = "/" + META_DIR + "/external/"
        p = p.replace("\\", "/")
        i = p.find(marker)
        if i < 0:
            return ""
        h, sep, _ = p[i + len(marker) :].partition("/")
        if not sep or not self.local_copy(h):
            return ""
        return h


def only_changes(base: list[FileEntry], working: list[FileEntry], paths: list[str]) -> tuple[list[FileEntry], list[FileEntry]]:
    """base with the files at paths as they are in working (or gone, if not
    there), and those working files."""
    now = {f.path: f for f in working}
    out = {f.path: f for f in base}
    picked = []
    for p in paths:
        if p in now:
            out[p] = now[p]
            picked.append(now[p])
        else:
            out.pop(p, None)
    files = sorted(out.values(), key=lambda f: f.path.encode("utf-8", "surrogateescape"))
    return files, picked


def keep_refs(prev: Manifest, external, packs, missing):
    """prev's outside samples, packs and missing samples added to those
    found: sets left out of a commit still use them."""
    have = {e.path for e in external}
    external = external + [e for e in prev.external or [] if e.path not in have]
    packs = packs + [x for x in prev.packs or [] if x not in packs]
    missing = missing + [x for x in prev.missing or [] if x not in missing]
    return external, packs, missing
