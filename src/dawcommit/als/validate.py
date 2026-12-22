"""The structural invariants Live relies on.

Ported from R3V internal/als/validate.go.
"""

from __future__ import annotations

import re

from ..goconv import atoi
from .als import LiveSet, is_pointee_tag
from .xmltree import Node

# Track references in routing targets ("AudioIn/Track.13/PostFX").
ROUTING_TRACK_RE = re.compile(r"Track\.(\d+)")


def units(s: LiveSet) -> list[Node]:
    """The top-level containers that own their pointee ids and the envelope
    references to them."""
    out = [t.elem for t in s.tracks()]
    for tag in ("MainTrack", "PreHearTrack"):
        e = s.live_set().child(tag)
        if e is not None:
            out.append(e)
    return out


def local_pointee_ids(unit: Node) -> set[str]:
    """The pointee ids defined inside unit."""
    return {e.attr("Id") for e in unit.iter() if e.has("Id") and is_pointee_tag(e.tag)}


def repr_strings(xs: list[str]) -> str:
    """Like Python's repr of a list of str, as R3V writes it: ['a', 'b']."""
    return "[" + ", ".join("'" + x + "'" for x in xs) + "]"


def repr_ints(xs: list[int]) -> str:
    """A list of ints as Python's repr writes it (as R3V's messages show them)."""
    return "[" + ", ".join(str(x) for x in xs) + "]"


def validate(s: LiveSet) -> list[str]:
    """Checks that Live can load a set: the problems a merge could leave behind.

    Args:
        s: The set.

    Returns:
        The problems found, for people (empty when there are none): duplicate
        pointee or track ids, NextPointeeId not past every pointee id, dangling
        automation references, return tracks not last, tracks outside their
        group, clip slots or sends that don't match the scenes or return
        tracks, and groups or routing targets that don't exist.
    """
    issues: list[str] = []
    add = issues.append

    # Pointees (what automation and modulation point at) need unique ids, and
    # NextPointeeId must be past them all: Live gives new pointees that id.
    counts: dict[int, int] = {}
    max_id = -1
    for e in s.pointee_elements():
        id = atoi(e.attr("Id"))[0]
        counts[id] = counts.get(id, 0) + 1
        max_id = max(max_id, id)
    dups = sorted(id for id, n in counts.items() if n > 1)
    if dups:
        add(f"duplicate pointee ids: {repr_ints(dups[:10])}{' ...' if len(dups) > 10 else ''}")
    if max_id >= 0 and s.next_pointee_id() <= max_id:
        add(f"NextPointeeId {s.next_pointee_id()} <= max pointee id {max_id}")

    # Automation refers to a pointee inside its own unit (a track, the main track).
    for unit in units(s):
        local = local_pointee_ids(unit)
        for ref in unit.iter("PointeeId"):
            if ref.attr("Value") not in local:
                add(f"{unit.tag} {unit.attr('Id')}: dangling PointeeId {ref.attr('Value')}")

    tracks = s.tracks()
    track_ids = {t.id for t in tracks}
    track_count: dict[str, int] = {}
    for t in tracks:
        track_count[t.id] = track_count.get(t.id, 0) + 1
    dup_tracks = [id for id, n in track_count.items() if n > 1]
    if dup_tracks:
        add(f"duplicate track ids: {repr_strings(dup_tracks)}")

    seen_return = False
    for t in tracks:
        if t.kind == "ReturnTrack":
            seen_return = True
        elif seen_return:
            add("return tracks must come after all other tracks")
            break

    # Group members must directly follow their group track (nested groups inside).
    open_: list[str] = []  # the groups open at this point, innermost last
    for t in tracks:
        if t.kind == "ReturnTrack":
            break
        while open_ and open_[-1] != t.group_id:  # close groups this track isn't in
            open_.pop()
        if t.group_id != "-1" and (not open_ or open_[-1] != t.group_id):
            add(f"track {t.id}: not placed inside its group {t.group_id}")
        if t.kind == "GroupTrack":
            open_.append(t.id)

    scenes = s.scene_count()
    n_returns = sum(1 for t in tracks if t.kind == "ReturnTrack")
    group_ids = {t.id for t in tracks if t.kind == "GroupTrack"}
    for t in tracks:
        if t.kind != "ReturnTrack":  # return tracks have no clip slots
            for seq in ("MainSequencer", "FreezeSequencer"):
                slots = t.elem.find(f"DeviceChain/{seq}/ClipSlotList")
                if slots is not None and len(slots.children) != scenes:
                    add(f"track {t.id} {seq}: {len(slots.children)} clip slots, {scenes} scenes")
        if t.kind == "GroupTrack":
            gs = t.elem.child("Slots")
            if gs is not None and len(gs.children) != scenes:
                add(f"group {t.id}: {len(gs.children)} slots, {scenes} scenes")
        # every track has one send per return track
        n = len(t.elem.find_all("DeviceChain/Mixer/Sends/TrackSendHolder"))
        if n != n_returns:
            add(f"track {t.id}: {n} sends, {n_returns} return tracks")
        if t.group_id != "-1" and t.group_id not in group_ids:
            add(f"track {t.id}: TrackGroupId {t.group_id} does not exist")
        for target in t.elem.iter("Target"):
            m = ROUTING_TRACK_RE.search(target.attr("Value"))
            if m and m.group(1) not in track_ids:
                add(f"track {t.id}: routing to missing track {target.attr('Value')}")

    sp = s.live_set().child("SendsPre")
    if sp is not None and len(sp.children) != n_returns:
        add(f"SendsPre has {len(sp.children)} entries, {n_returns} return tracks")
    return issues
