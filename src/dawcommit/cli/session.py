"""What the commands share: the project opened with its lock, the check
that Live hasn't a set of it open, merge choices from the flags."""

from __future__ import annotations

from ..platform import livecheck
from ..project import MergeOptions, Repo
from ..project.repo import Busy
from . import output as o


def merge_options(args) -> MergeOptions:
    """The merge options from the command line's ``--strategy`` and ``--resolve``.

    Args:
        args: The parsed command line.

    Returns:
        The strategy and the resolutions by conflict key.

    Raises:
        CLIError: A ``--resolve`` isn't ``KEY=ours|theirs|both``.
    """
    res = {}
    for r in args.resolve:
        k, sep, v = r.rpartition("=")
        if not sep or v not in ("ours", "theirs", "both"):
            raise o.usage(f"usage: --resolve KEY=ours|theirs|both (got {r!r})")
        res[k] = v
    return MergeOptions(strategy=args.strategy, resolutions=res)


class Session:
    """A project opened for a command: its lock taken (writing commands), and
    a switch left half-way put back first."""

    def __init__(self, args, out: o.Out, write: bool, command: str) -> None:
        self.repo = Repo.open(args.folder)
        self.release = None
        if write:
            self.release = self.repo.lock(args.wait, command)
        else:
            try:
                self.release = self.repo.lock(0, command)
            except Busy:  # someone else has it: read it as it is
                out.extra.update({"busy": True})
                holder = self.repo.lock_holder()
                if holder:
                    out.extra["holder"] = holder
        if self.release is not None:
            self._recover(out)

    def _recover(self, out: o.Out) -> None:
        """Puts back a switch left half-way, before the command runs.

        When files changed after the switch stopped, nothing is put back and the
        result says so (``unfinished``); otherwise it says what was restored
        (``recovered``).

        Args:
            out: Where those notes go.
        """
        r = self.repo
        id = r.unfinished_switch()
        if not id:
            return
        changed = r.changed_since_switch()
        if changed:
            out.extra["unfinished"] = {"version": id.removeprefix("work "), "code": "changed_since_switch",
                                       "message": "files changed after a switch stopped half-way", "paths": changed,
                                       "hint": o.HINTS["switch_unfinished"]}
            return
        notes = r.recover_switch()
        out.extra["recovered"] = {"action": "restored", "version": r.head(), "changes": id.startswith("work "),
                                  "relinked": notes}

    def __enter__(self) -> Repo:
        return self.repo

    def __exit__(self, *exc) -> None:
        if self.release is not None:
            self.release()


def guard_live(r: Repo, force: bool, why: str) -> None:
    """Refuses to rewrite the project's files while Live has one of its sets
    open, unless forced."""
    if force or "ableton-live" not in r.rules().running():
        return
    s = livecheck.open_set(r.root)
    if not s:
        return
    what = "a set of this project is open in Ableton Live" if s == "?" else f'"{s}" is open in Ableton Live'
    raise o.CLIError("set_open_in_live", f"{why}, but {what}.\nSave and close it in Live, then run this again "
                     "(or use --force if it is not open)", set=None if s == "?" else s)


