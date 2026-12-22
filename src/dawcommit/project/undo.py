"""Undoing a version: a new version that takes back what one version
changed, keeping everything done after it (git's revert).

Ported from R3V internal/project/undo.go. It is a 3-way merge with the
version as base, the latest as ours and the version before it as theirs:
only what that version changed goes back, and in a Live Set only the
settings it changed. Where a later version changed the same setting, that
is a conflict, decided like a merge's (keep current = ours, take back =
theirs). For a merge, the version before it is its first parent: undoing it
takes back what the merge brought in.

Uncommitted changes are kept as merging keeps them: a Live Set's are merged
in, other files the undo would change refuse it (commit or discard first).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..store import manifest as mf
from ..store.manifest import Manifest
from .merging import MergeConflict, MergeOptions, changes_either_way, file_changes
from .repo import R3VError, is_set

if TYPE_CHECKING:  # (each mixin's self: the Repo they make up, __init__.py)
    from . import Repo


class NothingToUndo(R3VError):
    """What the version changed is already gone, so there's nothing to undo."""
    code = "nothing_to_undo"

    def __init__(self) -> None:
        super().__init__("nothing to undo: what that version changed is already gone")


class UndoMixin:
    """The Repo's undo: a new version that takes back what one version changed."""
    def _undo_target(self: Repo, ref: str, opts: MergeOptions) -> tuple[Manifest, Manifest, list[str], Manifest]:
        """(the latest version, the files with ref's changes taken back, how
        sets were merged, ref's version)."""
        self.guard_latest()
        head = self.head()
        if not head:
            raise R3VError("nothing committed yet")
        id = self.resolve(ref)
        if not self.is_ancestor(id, head):
            raise R3VError("that version isn't in the history of the branch you're on")
        bad = self.load(id)
        if not bad.parents:
            raise R3VError("the first version can't be undone")
        before, cur = self.load(bad.parents[0]), self.load(head)
        self.ensure_hashes([f.hash for m in (bad, before, cur) for f in m.files or [] if is_set(f.path)])
        undone, log = self.merge_manifests(bad, cur, before, opts)
        return cur, undone, log, bad

    def undo_message(self: Repo, bad: Manifest) -> str:
        """The message of a version undoing another: ``Undo "<its title>"``."""
        title = mf.title(bad.message).strip()
        return f'Undo "{title}"' if title else "Undo version " + bad.id[:10]

    def preview_undo(self: Repo, ref: str) -> dict:
        """What undoing version ref would change and what clashes with later
        versions, without changing anything."""
        id = self.resolve(ref)
        bad = self.header(id)
        out = {"action": "undo", "version": bad, "changes": [], "conflicts": [], "message": self.undo_message(bad)}
        try:
            cur, undone, _, _ = self._undo_target(id, MergeOptions("fail"))
            out["changes"] = file_changes(cur, undone)
            if not out["changes"]:
                out["action"] = "nothing"
        except MergeConflict as e:
            out["conflicts"] = e.conflicts
            out["changes"] = changes_either_way(lambda opts: self._undo_target(id, opts)[:2])
        return out

    def undo_version(self: Repo, ref: str, message: str, opts: MergeOptions) -> dict:
        """Saves a version after the latest that takes back version ref's
        changes, and puts it in place."""
        cur, undone, log, bad = self._undo_target(ref, opts)
        if not file_changes(cur, undone):
            raise NothingToUndo()
        undone.parents = [cur.id]
        undone.message = message or self.undo_message(bad)
        changes = self.status()
        self.save(undone)
        out: dict[str, Any] = {"action": "undone", "undone": bad.id, "from": cur.id, "to": undone.id,
                               "saved": undone.id, "merged": log}
        if changes:
            out["relinked"] = self.put_keeping_work(cur, undone, changes, "undoing a version", "an undo")
            out["kept_work"] = True
        else:
            out["relinked"] = self.put_files(undone, undone.id, undone.id)
            self.set_branch_head(self.branch_name(), undone.id)
        return out
