"""A project: versions of an Ableton project folder, kept in its .r3v folder
as R3V keeps them."""

from .branches import BranchMixin, NoBranch
from .checkout import CheckoutMixin, HistoryMixin
from .commit import CommitMixin
from .log import LogMixin
from .merging import ConflictItem, MergeConflict, MergeMixin, MergeOptions, TouchedChanges
from .parking import ParkedHere, ParkingMixin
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
from .status import StatusMixin
from .undo import NothingToUndo, UndoMixin


class Repo(UndoMixin, MergeMixin, ParkingMixin, BranchMixin, HistoryMixin, CheckoutMixin, CommitMixin, StatusMixin,
           LogMixin, _Base):
    """An Ableton project folder with its versions."""


__all__ = ["Repo", "R3VError", "NotRepo", "UnknownKind", "NothingToSnapshot", "Dirty", "OlderVersion",
           "SwitchUnfinished", "Busy", "FilesInUse", "Change", "MergeOptions", "MergeConflict", "ConflictItem",
           "NoBranch", "ParkedHere", "TouchedChanges", "NothingToUndo"]
