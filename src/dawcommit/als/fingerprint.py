"""Fingerprints: a hash of an element's musical content, ignoring what Live
rewrites on every save.

Ported from R3V internal/als/fingerprint.go.
"""

from __future__ import annotations

import hashlib

from ..goconv import trim_space
from .als import TRACK_TAGS
from .xmltree import Node

# Subtrees Live rewrites on save without a musical change: serialization
# counters, LOM handles, playhead, selection and view state.
NOISE_ELEMENTS = frozenset({
    "LomId", "LomIdView", "IsContentSelectedInDocument",
    "ViewData", "ViewStates", "CurrentTime",
    "HighlightedTrackIndex", "TimeSelection",
    "ClipEnvelopeChooserViewState", "LastSelectedTimeableIndex",
    "LastSelectedClipEnvelopeIndex", "ScrollerTimePreserver",
    "SessionScrollPos", "SequencerNavigator", "SelectedDevice",
    "SelectedEnvelope", "IsExpanded", "BreakoutIsExpanded",
    "IsFolded", "ViewStateSessionTrackWidth", "WinPosX",
    "WinPosY", "OverwriteProtectionNumber",
    "IsArmed",  # record arm is per-session operator state
    "SavedPlayingSlot",  # which session clip was playing at save time
    "EffectiveName",  # derived by Live from UserName, devices and track position
    "TrackUnfolded",  # group fold state
    "TakeId",  # lazily assigned (-1 -> 0) when Live reopens a set
})

# Attributes that are view state.
NOISE_ATTRS = frozenset({"SelectedToolPanel", "SelectedTransformationName", "SelectedGeneratorName"})

# Where a sample is on this computer (FileRef children). Samples are
# relinked on each computer; a sample is the same while its size and CRC
# (OriginalFileSize, OriginalCrc) are.
FILE_LOCATION = frozenset({"Path", "RelativePath", "RelativePathType"})


def keeps_id(tag: str) -> bool:
    """Whether an element's Id attribute is identity (a track's), not noise."""
    # Only track ids carry identity we care about; every other Id is a
    # positional index, a serialization counter, or a pointee id.
    return tag in TRACK_TAGS


def _feed(root: Node, parts: list[str], skip: frozenset[str]) -> None:
    """Adds an element's content, as text pieces, to a fingerprint's parts.

    View state (NOISE_ELEMENTS, NOISE_ATTRS) and ids that are only positions
    are left out.

    Args:
        root: The element.
        parts: Where the pieces go.
        skip: More element tags to leave out.
    """
    # Iterative (sets nest deep): ("open", node) and ("close", None) steps.
    stack: list[Node | None] = [root]
    while stack:
        e = stack.pop()
        if e is None:
            parts.append("</>")
            continue
        if e.tag in NOISE_ELEMENTS or e.tag in skip:
            continue
        parts.append("<" + e.tag)
        for k in sorted(a[0] for a in e.attrs):  # attributes by name: their order doesn't matter
            if k in NOISE_ATTRS or (k == "Id" and not keeps_id(e.tag)):
                continue
            parts.append(" " + k + "=" + e.attr(k))
        parts.append(">")
        text = trim_space(e.text)  # whitespace around text is indentation, not content
        if text:
            parts.append(text)
        stack.append(None)  # its end marker, popped after its children
        is_fileref = e.tag == "FileRef"
        for c in reversed(e.children):
            if is_fileref and c.tag in FILE_LOCATION:  # where a sample is on this computer: not what it is
                continue
            stack.append(c)


def fingerprint(e: Node | None, *skip: str) -> str:
    """Hashes e's musical content, ignoring noise and any subtree whose tag
    is in skip. None hashes to "<none>"."""
    if e is None:
        return "<none>"
    parts: list[str] = []
    _feed(e, parts, frozenset(skip))
    return hashlib.sha1("".join(parts).encode("utf-8")).hexdigest()
