"""A project: versions of an Ableton project folder, kept in its .r3v folder
as R3V keeps them."""

from .branches import BranchMixin, ConflictItem, MergeConflict, MergeOptions, NoBranch, ParkedHere, TouchedChanges
from .checkout import CheckoutMixin, HistoryMixin
from .repo import (
    Busy,
    Change,
    Dirty,
    FilesInUse,
    NothingToSnapshot,
    NotRepo,
    OlderVersion,
    R3VError,
    SwitchUnfinished,
    UnknownKind,
    _Base,
)
from .undo import NothingToUndo, UndoMixin


class Repo(UndoMixin, BranchMixin, HistoryMixin, CheckoutMixin, _Base):
    """An Ableton project folder with its versions."""


__all__ = ["Repo", "R3VError", "NotRepo", "UnknownKind", "NothingToSnapshot", "Dirty", "OlderVersion",
           "SwitchUnfinished", "Busy", "FilesInUse", "Change", "MergeOptions", "MergeConflict", "ConflictItem",
           "NoBranch", "ParkedHere", "TouchedChanges", "NothingToUndo"]
