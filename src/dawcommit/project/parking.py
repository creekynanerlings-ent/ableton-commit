"""Parking: changes not yet a version, kept aside when leaving a branch or
version and brought back on returning.

Ported from R3V internal/project (parked.go).
"""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Any

from .. import gojson
from ..store.manifest import Manifest
from ..store.store import write_atomic
from .merging import MergeConflict, MergeOptions
from .repo import NothingToSnapshot, R3VError, now_rfc3339

if TYPE_CHECKING:  # (each mixin's self: the Repo they make up, __init__.py)
    from . import Repo

PARKED_DIR = "parked"


ARRIVED_FILE = "arrived"


KEPT_WORK_FILE = "kept-work"


class ParkedHere(R3VError):
    """Changes are parked at this place already, so new ones can't be."""
    code = "changes_parked_here"

    def __init__(self) -> None:
        super().__init__("changes are parked here already: bring them back or discard them first")


class ParkingMixin:
    # --- parking ---

    """The Repo's parking: unsaved changes kept aside on a switch, and brought back on return."""
    def _parked_path(self: Repo, branch: str, at: str) -> str:
        """The record of the changes parked at a branch (and version)."""
        return os.path.join(self.dir, PARKED_DIR, _parked_file(branch, at))

    def parked_sets(self: Repo) -> list[dict]:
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

    def parked_at(self: Repo, branch: str, at: str) -> dict | None:
        """The changes parked at a place.

        Args:
            branch: The branch.
            at: The version ("" for the branch's latest).

        Returns:
            Their record, or None.
        """
        return next((p for p in self.parked_sets() if p["branch"] == branch and p.get("at", "") == at), None)

    def _write_parked(self: Repo, p: dict) -> None:
        """Writes the record of parked changes."""
        rec = {"version": p["version"], "base": p["base"], "branch": p["branch"]}
        if p.get("at"):
            rec["at"] = p["at"]
        rec.update({"files": p["files"], "bytes": p["bytes"], "since": p["since"]})
        write_atomic(self._parked_path(p["branch"], p.get("at", "")), (gojson.marshal_indent(rec) + "\n").encode())

    def drop_parked(self: Repo, p: dict) -> None:
        """Removes the record of parked changes (their snapshot stays)."""
        try:
            os.remove(self._parked_path(p["branch"], p.get("at", "")))
        except FileNotFoundError:
            pass

    def place(self: Repo) -> tuple[str, str]:
        """Where the project is: its branch, and the older version it's on
        ("" on the latest)."""
        return self.branch_name(), self.head() if self.on_older_version() else ""

    def park_changes(self: Repo) -> dict | None:
        """Keeps the uncommitted changes as a parked set at the place the
        project is (None when there are none)."""
        branch, at = self.place()
        try:
            with self.every_change():
                m, ix = self.working_manifest("Parked changes")
        except NothingToSnapshot:
            return None
        if self.parked_at(branch, at) is not None:
            raise ParkedHere()
        base = self.head()
        known = {f.path: f for f in ((self.load(base).files or []) if base else [])}
        hashes = {f.hash for f in known.values()}
        p: dict[str, Any] = {"base": base, "branch": branch, "at": at, "files": 0, "bytes": 0, "since": now_rfc3339()}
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

    def arriving(self: Repo, p: dict, target: Manifest) -> tuple[Manifest, bool, bool]:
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

    def switch_keeping(self: Repo, target: Manifest, branch: str, at: str) -> tuple[dict, list[str]]:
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

    def arrived(self: Repo) -> None:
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

    def tidy_parked(self: Repo) -> None:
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

    def keep_work(self: Repo, *ids: str) -> None:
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

    def bring_parked(self: Repo, branch: str, at: str, opts: MergeOptions) -> list[str]:
        """Brings a parked set into the project where it is, merged with the
        files here (uncommitted changes and all). Its record goes."""
        p = self.parked_at(branch, at)
        if p is None:
            raise R3VError("nothing is parked there")
        self.tidy_parked()
        parked = self.load(p["version"])
        base = self.load(p["base"]) if p["base"] else Manifest(files=[])
        keep: list[str] = []
        try:
            with self.every_change():
                work, ix = self.working_manifest("Uncommitted work, kept while bringing parked changes")
            self.save(work)
            ix.save()
            keep.append(work.id)
        except NothingToSnapshot:
            work = self.load(self.head())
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

    def discard_parked(self: Repo, branch: str, at: str) -> None:
        """Throws away the changes parked at a place, and their snapshot.

        Args:
            branch: The branch.
            at: The version ("" for the branch's latest).

        Raises:
            R3VError: Nothing is parked there.
        """
        p = self.parked_at(branch, at)
        if p is None:
            raise R3VError("nothing is parked there")
        self.drop_parked(p)
        try:
            os.remove(self.snapshot_path(p["version"]))
        except FileNotFoundError:
            pass


def _parked_file(branch: str, at: str) -> str:
    """The file name of a parked set's record: ``BRANCH.json`` or ``BRANCH@VERSION.json``."""
    return f"{branch}.json" if not at else f"{branch}@{at}.json"
