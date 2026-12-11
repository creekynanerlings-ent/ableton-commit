"""Weights: how much a change matters to the music, from least to most. The
app shows small changes quietly and big ones loudly; a plugin re-saving its
own state (many do whenever a set is saved) is almost never the user.

Ported from R3V internal/diff/weight.go.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .diff import SetDiff, TrackChange

NOISE = "noise"  # a plugin's opaque state changed by itself
TIDY = "tidy"  # names, colors, order, groups, locators
MIX = "mix"  # volume, pan, sends, routing, automation
SOUND = "sound"  # devices added or removed, their settings
ARRANGEMENT = "arrangement"  # clips, notes, tracks added or removed, tempo, scenes

_RANK = {"": -1, NOISE: 0, TIDY: 1, MIX: 2, SOUND: 3, ARRANGEMENT: 4}


def heavier(a: str, b: str) -> str:
    """The weightier of a and b."""
    return b if _RANK[b] > _RANK[a] else a


def detail_weight(d: str) -> str:
    """Weighs one line of TrackChange.details."""
    if d.startswith(("renamed:", "group:")) or d == "~ other changes":
        return TIDY
    if d.startswith(("+ device ", "- device ")):
        return SOUND
    if d.startswith("~ device "):
        return NOISE if d.endswith(": plugin state changed (opaque)") else SOUND
    if d.startswith(("+ clip ", "- clip ")):
        return ARRANGEMENT
    if d.startswith("~ clip "):
        # Only its name or color: tidying.
        what = d[d.rfind(": ") + 2 :].removesuffix(" changed")
        return TIDY if all(p in ("name", "color") for p in what.split(", ")) else ARRANGEMENT
    if d.startswith(("mixer ", "sends:", "routing ", "+ automation ", "- automation ", "~ automation ")):
        return MIX
    if d.startswith("devices:"):  # a new track's devices
        return ARRANGEMENT
    return TIDY


def track_weight(tc: TrackChange) -> str:
    """A track added or removed is arrangement, otherwise its heaviest
    detail."""
    if tc.status != "modified":
        return ARRANGEMENT
    w = ""
    for d in tc.details:
        w = heavier(w, detail_weight(d))
    return w or TIDY


def global_weight(g: str) -> str:
    """Weighs one line of SetDiff.global_changes."""
    if g.startswith("tempo:") or g == "scenes changed":
        return ARRANGEMENT
    if g == "grooves changed":
        return SOUND
    if g in ("main changed", "sends_pre changed") or g.startswith("main track "):
        return MIX
    return TIDY  # locators, transport


def set_weight(d: SetDiff) -> str:
    """The heaviest change in the set."""
    w = TIDY if d.order_changed else ""
    for g in d.global_changes:
        w = heavier(w, global_weight(g))
    for tc in d.track_changes:
        w = heavier(w, track_weight(tc))
    return w
