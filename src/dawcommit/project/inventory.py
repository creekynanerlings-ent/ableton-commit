"""What a project's folder holds, for a project check: R3V's Inventory
(internal/project/inventory.go). Read only: unlike a snapshot, samples
outside the project are not copied anywhere."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from ..als.als import UNREADABLE, LiveSet, PluginRef, creator_of
from . import Repo
from .checkout import EXTERNAL_DIR
from .repo import is_set


@dataclass
class SetInventory:
    """One Live Set in the project check.

    Attributes:
        path: Its path in the project.
        plugins: The plugins it uses.
    """
    path: str
    version: str = ""  # the Live version that saved it ("12.1.5")
    creator: str = ""  # as the file's header says it ("Ableton Live 12.1.5")
    plugins: list[PluginRef] = field(default_factory=list)
    error: str = ""  # it couldn't be read


@dataclass
class SampleInventory:
    """Where a project's samples are: in the project, elsewhere, in packs, or missing."""
    in_project: int = 0  # in the project folder
    external: list[tuple[str, int]] = field(default_factory=list)  # elsewhere: kept with the versions
    packs: list[str] = field(default_factory=list)  # from Live packs: not kept (each computer has its packs)
    pack_refs: int = 0  # how many samples come from packs
    missing: list[str] = field(default_factory=list)  # not found


@dataclass
class Inventory:
    """The project check: the files tracked and left out, the sets, and the samples."""
    files: int = 0  # tracked files
    bytes: int = 0
    ignored: int = 0  # files the rules leave out (Live's backups, caches)
    ignored_bytes: int = 0
    sets: list[SetInventory] = field(default_factory=list)
    samples: SampleInventory = field(default_factory=SampleInventory)

    def to_json(self) -> dict:
        """The check as JSON, as ``dcm check --json`` and the app give it."""
        return {
            "files": self.files, "bytes": self.bytes, "ignored": self.ignored, "ignored_bytes": self.ignored_bytes,
            "sets": [{"path": s.path, "version": s.version, "creator": s.creator, "error": s.error,
                      "plugins": [{"name": p.name, "format": p.format} for p in s.plugins]} for s in self.sets],
            "samples": {"in_project": self.samples.in_project, "pack_refs": self.samples.pack_refs,
                        "packs": self.samples.packs, "missing": self.samples.missing,
                        "external": [{"path": p, "size": n} for p, n in self.samples.external]},
        }


def inventory(r: Repo) -> Inventory:
    """Looks through the project folder."""
    inv = Inventory()
    # Each sample is counted once, however many sets and clips use it.
    s_in: set[str] = set()
    s_ext: set[str] = set()
    s_pack: set[str] = set()
    s_missing: set[str] = set()
    kept = os.path.join(r.dir, EXTERNAL_DIR)
    for f in r.scan(with_ignored=True):
        if f.ignored:
            inv.ignored += 1
            inv.ignored_bytes += f.size
            continue
        inv.files += 1
        inv.bytes += f.size
        if not is_set(f.rel):
            continue
        si = SetInventory(path=f.rel, creator=creator_of(r.abs(f.rel)))
        try:
            ls = LiveSet.load(r.abs(f.rel))
        except UNREADABLE as e:  # (a set Live can't have written: reported, not fatal)
            si.error = str(e) or type(e).__name__
            inv.sets.append(si)
            continue
        si.version, si.plugins = ls.version(), ls.plugin_refs()
        inv.sets.append(si)
        for ref in ls.sample_refs():
            key = ref.path + "|" + ref.relative_path  # a sample in the project: by both its paths
            if ref.pack:  # from a Live pack: each computer has its own packs
                inv.samples.pack_refs += 1
                if ref.pack not in s_pack:
                    s_pack.add(ref.pack)
                    inv.samples.packs.append(ref.pack)
            elif ref.relative_path_type == "3":  # relative to the project (Live's Collect All and Save)
                if not os.path.exists(r.abs(ref.relative_path)):
                    if ref.relative_path not in s_missing:
                        s_missing.add(ref.relative_path)
                        inv.samples.missing.append(ref.relative_path)
                elif key not in s_in:
                    s_in.add(key)
                    inv.samples.in_project += 1
            elif ref.path:  # an absolute path: in the project, kept with the versions, elsewhere, or gone
                p = os.path.normpath(ref.path)
                if _under(p, kept):  # relinked to the copy kept with the versions
                    if ref.path not in s_ext:
                        s_ext.add(ref.path)
                        inv.samples.external.append((ref.path, _size(p)))
                    continue
                if r.in_project(ref.path):
                    if key not in s_in:
                        s_in.add(key)
                        inv.samples.in_project += 1
                    continue
                if ref.path in s_ext:
                    continue
                if not os.path.exists(p):
                    if ref.path not in s_missing:
                        s_missing.add(ref.path)
                        inv.samples.missing.append(ref.path)
                    continue
                s_ext.add(ref.path)
                inv.samples.external.append((ref.path, _size(p)))
    inv.samples.packs.sort()
    inv.samples.missing.sort()
    inv.samples.external.sort()
    return inv


def _under(p: str, folder: str) -> bool:
    """Whether a path is in a folder (False on another drive)."""
    try:
        rel = os.path.relpath(p, folder)
    except ValueError:
        return False
    return not rel.startswith("..") and not os.path.isabs(rel)


def _size(p: str) -> int:
    """A file's size (0 when it can't be read)."""
    try:
        return os.path.getsize(p)
    except OSError:
        return 0
