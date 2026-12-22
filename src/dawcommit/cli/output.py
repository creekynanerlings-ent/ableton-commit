"""Output for programs (the app and the plugin, AI agents): with
--json a command prints one JSON object on stdout and nothing else:

    {"schema": 1, "ok": true, "command": "status", "result": {...}}
    {"schema": 1, "ok": false, "command": "commit", "error": {"code": "merge_conflict", ...}}

Errors have a fixed code and an exit status by kind: 2 usage, 3 merge
conflict, 4 a set is open in Live, 5 try again later, 6 not a project or
needs another R3V, 1 anything else. Ported from R3V cli/output.go: the same
codes, fields and statuses.
"""

from __future__ import annotations

import sys
from typing import Any

from .. import gojson
from ..store import manifest as mf
from ..store.blob import NewerFormatError as BlobNewer
from ..store.manifest import Manifest

SCHEMA = 1

EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_CONFLICT = 3
EXIT_LIVE_OPEN = 4
EXIT_LATER = 5
EXIT_UPGRADE = 6

HINTS = {
    "not_a_project": "run it in a project folder DAW Commit tracks (dcm init)",
    "project_busy": "the app or another command is working on the project: try again in a moment (or wait longer: --wait SECONDS)",
    "newer_version_needed": "install the current DAW Commit",
    "unsaved_changes": 'commit them first: dcm commit -m "..."',
    "on_older_version": "go back to the latest version: dcm goto latest",
    "switch_unfinished": "run any dcm command to let it finish or roll back the step; if it reports changed_since_switch, "
                         "ask the user, then dcm goto <version> --force",
    "changes_parked_here": "bring them back or discard them first: dcm parked",
    "merge_conflict": "choose how to resolve: --strategy ours | theirs | both, or each by its key: --resolve <key>=<choice>",
    "set_open_in_live": "ask the user to save and close the set in Live; use --force only if it is not open",
}

EXITS = {"usage": EXIT_USAGE, "merge_conflict": EXIT_CONFLICT, "set_open_in_live": EXIT_LIVE_OPEN,
         "project_busy": EXIT_LATER, "not_a_project": EXIT_UPGRADE, "newer_version_needed": EXIT_UPGRADE}


class CLIError(Exception):
    """An error as the CLI reports it: a code, a message, a hint and an exit status.

    Attributes:
        code: The error code (``usage``, ``merge_conflict``, ...).
        exit: The exit status for the code.
        hint: What to do about it ("" when nothing to say).
        fields: More fields for the JSON error (conflicts, holder, ...).
    """
    def __init__(self, code: str, message: str, hint: str = "", **fields) -> None:
        super().__init__(message)
        self.code = code
        self.exit = EXITS.get(code, EXIT_ERROR)
        self.hint = hint or HINTS.get(code, "")
        self.fields = fields


def usage(message: str) -> CLIError:
    """A usage error.

    Args:
        message: What's wrong with the command line.

    Returns:
        The error, to raise.
    """
    return CLIError("usage", message)


def classify(err: BaseException) -> CLIError:
    """Gives err its code."""
    from ..project import Busy, MergeConflict, NoBranch, TouchedChanges

    if isinstance(err, CLIError):
        return err
    if isinstance(err, (mf.NewerFormatError, BlobNewer)):
        return CLIError("newer_version_needed", str(err))
    if isinstance(err, TouchedChanges):
        return CLIError("unsaved_changes", str(err), details={"files": err.paths},
                        hint='the merge writes or deletes these files: commit them first (dcm commit -m "..." FILES), or discard them')
    if isinstance(err, MergeConflict):
        return CLIError("merge_conflict", str(err), conflicts=[conflict_json(c) for c in err.conflicts])
    if isinstance(err, Busy):
        return CLIError("project_busy", str(err), holder=err.holder)
    if isinstance(err, NoBranch):
        return CLIError("error", str(err), suggestion=err.suggestion)
    code = getattr(err, "code", "")
    if code and code != "error":
        return CLIError(code, str(err))
    return CLIError("error", str(err) or type(err).__name__)


class Out:
    """Where a command's result goes: JSON (one object) or text."""

    def __init__(self, json_mode: bool, stdout=None, stderr=None) -> None:
        self.json = json_mode
        self.stdout = stdout or sys.stdout
        self.stderr = stderr or sys.stderr
        self.extra: dict = {}  # added to every result (recovered, unfinished, busy)

    def result(self, command: str, v: dict, text) -> None:
        """Reports a command's result: one JSON object, or text.

        Args:
            command: The command's name.
            v: The result, for ``--json`` (with ``extra`` added).
            text: Called to print the result as text instead.
        """
        if self.json:
            v = {**v, **self.extra}
            self._print({"schema": SCHEMA, "ok": True, "command": command, "result": v})
        else:
            text()

    def fail(self, command: str, err: BaseException) -> int:
        """Reports an error: as a JSON object with ``--json``, else on stderr.

        Args:
            command: The command's name.
            err: The error; ``classify`` gives it its code.

        Returns:
            The exit status for it.
        """
        ce = classify(err)
        if self.json:
            e: dict[str, Any] = {"code": ce.code, "message": str(ce)}
            if ce.hint:
                e["hint"] = ce.hint
            e["exit"] = ce.exit
            for k, v in ce.fields.items():
                if v not in (None, "", [], {}):
                    e[k] = v
            e.update(self.extra)
            self._print({"schema": SCHEMA, "ok": False, "command": command, "error": e})
        else:
            print("error:", ce, file=self.stderr)
            if ce.code == "merge_conflict":
                print(ce.hint, file=self.stderr)
        return ce.exit

    def text(self, msg: str = "") -> None:
        """Prints a line of text output."""
        print(msg, file=self.stdout)

    def lines(self, msgs: list[str], empty: str = "") -> None:
        """Each of msgs on its line; empty when there are none."""
        for m in msgs:
            self.text(m)
        if not msgs and empty:
            self.text(empty)

    def _print(self, v) -> None:
        """Prints a JSON value as R3V indents it."""
        self.stdout.write(gojson.marshal_indent(_plain(v)) + "\n")
        self.stdout.flush()


def _plain(v):
    """JSON-ready: dicts, lists and scalars only."""
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, Manifest):
        return version_json(v)
    if hasattr(v, "to_json"):
        return _plain(v.to_json())
    return v


# --- results ---


def version_json(m: Manifest) -> dict:
    """A version as JSON, with R3V's fields in R3V's order.

    Args:
        m: The version's manifest.

    Returns:
        Its id, time, author, message and parents, and the branch, actor and
        totals when it has them.
    """
    out: dict[str, Any] = {"id": m.id, "time": m.time, "author": m.author}
    if m.author_id:
        out["author_id"] = m.author_id
    out["message"] = m.message
    out["parents"] = list(m.parents or [])
    if m.branch:
        out["made_on"] = m.branch
    if m.actor is not None and not m.actor.empty():
        out["actor"] = m.actor.to_json()
    return out


def change_json(c) -> dict:
    """A change as JSON.

    Args:
        c: The change.

    Returns:
        Its path and status, where it moved from, and for a Live Set what
        changed in it, line by line.
    """
    out = {"path": c.path, "status": c.status}
    if c.from_:
        out["from"] = c.from_
    if c.edited:
        out["edited"] = True
    if c.set_diff is not None:
        lines = [l for l in c.set_diff.render().split("\n") if l.strip()]
        if lines:
            out["set_changes"] = lines
        w = c.set_diff.weight()
        if w:
            out["weight"] = w
    return out


def conflict_json(c) -> dict:
    """A merge conflict as JSON.

    Args:
        c: The conflict.

    Returns:
        Its key, file, unit and description; a text file's hunk, or a setting's
        value on each side, when it has them.
    """
    out = {"key": c.key, "file": c.file, "unit": c.unit, "description": c.description,
           "can_keep_both": c.can_keep_both}
    if c.hunk:
        out.update({"hunk": c.hunk, "base": c.base, "ours": c.ours, "theirs": c.theirs})
    if getattr(c, "setting", ""):
        out.update({"setting": c.setting, "ours_value": c.ours_value, "theirs_value": c.theirs_value})
    return out


def parked_json(p: dict) -> dict:
    """Parked changes as JSON.

    Args:
        p: The parked set's record.

    Returns:
        Its branch (and version), base, files, bytes and since.
    """
    out = {"branch": p["branch"]}
    if p.get("at"):
        out["at"] = p["at"]
    out.update({"base": p["base"], "files": p["files"], "bytes": p["bytes"], "since": p["since"]})
    return out
