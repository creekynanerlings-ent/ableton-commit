"""A track-level 3-way merge of Live Sets.

Units of merge:
  - each track (matched by track Id; Live keeps it stable across saves)
  - each (track, return track) send, merged independently from the track body
  - each track's placement (group membership and output routing)
  - track order
  - set-wide sections: main track (tempo, master chain), transport,
    locators, scenes, groove pool

After units are chosen the result is repaired so Live can load it: send and
clip-slot lists are rebuilt to match return tracks / scenes, pointee ids that
collide are renumbered (with their envelope references), dangling automation
is dropped and NextPointeeId is advanced.

Ported from R3V internal/merge/merge.go; its output is pinned by R3V's
golden tests (testdata/golden), byte for byte.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..als.als import LiveSet, Track, is_pointee_tag
from ..als.fingerprint import fingerprint
from ..als.validate import ROUTING_TRACK_RE, local_pointee_ids, units, validate
from ..als.xmltree import Node
from ..diff.diff import GLOBAL_SECTIONS, section_elems, section_fingerprint
from ..goconv import atoi, trim_space
from .deep import DeepMerger, ValueConflict

STRATEGIES = ("fail", "ours", "theirs", "both")

# Sends are merged per (track, return); placement separately; clip slots are
# compared by content only.
PLACEMENT_PATHS = ("TrackGroupId", "DeviceChain/AudioOutputRouting")
TRACK_SKIP = ("Sends", "ClipSlotList", "Slots", "TrackGroupId", "AudioOutputRouting")
# Inside a track merged value by value: what other units merge (sends,
# placement) stays as ours has it here.
DEEP_SKIP = ("Sends", "TrackGroupId", "AudioOutputRouting")
AUTO_NUMBER_RE = re.compile(r"^\d+-")

# Marks an absent unit in 3-way comparisons (fingerprints are never empty).
NONE = ""


@dataclass
class Conflict:
    """A merge unit both sides changed differently, and how it was settled.

    Attributes:
        key: Identifies the unit, stable for the same inputs: ``track:<id>``,
            ``placement:<id>``, ``send:<track>:<return>``, ``section:<name>``,
            ``order``, or ``track:<id>/<setting>`` for one setting. Pass it back
            in resolutions to decide this conflict.
        unit: The unit, for people (a track's name, a section).
        description: What both sides did.
        resolution: The side taken: ``ours``, ``theirs`` or ``both``.
        unresolved: The strategy for this conflict was ``fail``.
        setting: For one setting inside a track: which (e.g. ``Mixer › Volume``).
        ours_value: That setting's value on our side, for people.
        theirs_value: That setting's value on their side, for people.
    """
    # Identifies the merge unit, stable for the same inputs: "track:<id>",
    # "placement:<id>", "send:<track>:<return>", "section:<name>" or
    # "order". Pass it back in resolutions to decide this conflict.
    key: str
    unit: str
    description: str
    resolution: str
    unresolved: bool = False  # the strategy for this conflict was "fail"
    # One setting inside a track ("track:<id>/<setting key>"): what it is and
    # its value on each side, for people.
    setting: str = ""
    ours_value: str = ""
    theirs_value: str = ""


@dataclass
class Result:
    """What a merge made.

    Attributes:
        merged: The merged Live Set.
        log: One line per decision taken, for the report.
        conflicts: Every unit both sides changed, with its resolution.
        issues: Problems ``validate`` found in the merged set (empty when Live
            can load it).
    """
    merged: LiveSet
    log: list[str] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)

    def report(self) -> str:
        """The merge's log, conflicts and validation issues as indented text.

        Returns:
            The report, or ``(nothing to merge)`` when there was nothing to do.
        """
        lines = ["  " + l for l in self.log] or ["  (nothing to merge)"]
        if self.conflicts:
            lines.append(f"\n{len(self.conflicts)} conflict(s):")
            lines += [f"  ! {c.unit}: {c.description} -> {c.resolution}" for c in self.conflicts]
        if self.issues:
            lines.append("\nvalidation issues:")
            lines += ["  x " + i for i in self.issues]
        return "\n".join(lines)


def merge(base: LiveSet, ours: LiveSet, theirs: LiveSet, strategy: str,
          resolutions: dict[str, str] | None = None, deep: bool = True) -> Result:
    """A 3-way merge; ours is the starting point and theirs' changes are
    applied on top. resolutions decide individual conflicts by key; strategy
    (fail | ours | theirs | both) the others. deep merges a track both sides
    changed value by value (deep.py); without it a track is one unit, as in
    R3V."""
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy {strategy!r}")
    for k, v in (resolutions or {}).items():
        if v not in STRATEGIES:
            raise ValueError(f"unknown resolution {v!r} for {k}")
    m = _Merger(base, ours, theirs, strategy, resolutions or {})
    m.deep = deep
    m.run()
    return m.result


def three_way(fb: str, fo: str, ft: str) -> str:
    """Which side wins for one unit, from its fingerprints.

    Args:
        fb: The unit's fingerprint in the base (the common ancestor).
        fo: Its fingerprint in ours.
        ft: Its fingerprint in theirs.

    Returns:
        ``ours`` when theirs didn't change it (or both made the same change),
        ``theirs`` when only theirs changed it, else ``conflict``.
    """
    if fo == ft or ft == fb:
        return "ours"
    if fo == fb:
        return "theirs"
    return "conflict"


def _placement_fp(e: Node) -> str:
    """A track's placement as one fingerprint: its group and its output routing.

    Args:
        e: The track's element.

    Returns:
        The fingerprints of PLACEMENT_PATHS, joined.
    """
    return "|".join(fingerprint(e.find(p)) for p in PLACEMENT_PATHS)


def _parent_of(e: Node, path: str) -> Node:
    """The parent of the element at a slash path relative to e."""
    i = path.rfind("/")
    return e.need(path[:i]) if i >= 0 else e


def _replace_child(e: Node, path: str, n: Node) -> None:
    """Replaces the element at path with n, keeping position and tail."""
    _parent_of(e, path).replace(e.need(path), n)


def _replace_at(parent: Node, old: Node, n: Node) -> None:
    """Swaps old for n keeping position; n keeps its own tail."""
    parent.children[parent.index_of(old)] = n


def retail(parent: Node) -> None:
    """Re-indents children after structural edits (Live uses tabs)."""
    if not parent.children:
        parent.text = ""
        return
    indent = parent.text if parent.text != "" and trim_space(parent.text) == "" else "\n"
    for k in parent.children:
        k.tail = indent
    parent.children[-1].tail = indent[:-1] if indent.endswith("\t") else indent


def _only(ident: dict[str, str], side: str) -> bool:
    """Whether a merged track came from one side only.

    Args:
        ident: The track's id on each side it exists on.
        side: ``base``, ``ours`` or ``theirs``.

    Returns:
        True when the track exists on that side and no other.
    """
    return side in ident and len(ident) == 1


class _Merger:
    """One three-way merge of Live Sets; ``run`` does it, unit by unit.

    The merged set starts as a copy of ours; units theirs changed are copied in,
    then the result is repaired so Live can load it (see the module docstring).
    """
    def __init__(self, base: LiveSet, ours: LiveSet, theirs: LiveSet, strategy: str,
                 resolutions: dict[str, str]) -> None:
        self.base, self.ours, self.theirs = base, ours, theirs
        self.sides = {"base": base, "ours": ours, "theirs": theirs}
        self.strategy = strategy
        self.resolutions = resolutions
        self.merged = ours.clone()
        self.result = Result(merged=self.merged)
        # Nodes copied from theirs or synthesized; their pointee ids yield to
        # ours' on collision. Recorded at copy time because ours' nodes may
        # later be attached under an imported track (e.g. send holders).
        self.imported: set[Node] = set()
        # merged track element -> ident (side -> track id), in insertion order.
        self.idents: dict[Node, dict[str, str]] = {}
        self.theirs_renumber: dict[str, str] = {}  # theirs track id -> new id
        self.next_track_id = 0
        self.by_id: dict[str, dict[str, Track]] = {}  # side -> id -> track (sides never change)
        self.fp_mem: dict[Node, str] = {}
        self.deep = True
        for name, s in self.sides.items():
            self.by_id[name] = s.track_by_id()
            for t in s.tracks():
                n, ok = atoi(t.id)
                if ok:
                    self.next_track_id = max(self.next_track_id, n + 1)
        if self.next_track_id == 0:
            self.next_track_id = 1

    # --- helpers ---

    def log(self, msg: str) -> None:
        """Adds a line to the merge's log."""
        self.result.log.append(msg)

    def conflict(self, key: str, unit: str, description: str, resolution: str) -> None:
        """Records a conflict and the resolution it got.

        Args:
            key: The unit's conflict key.
            unit: The unit, for people.
            description: What both sides did.
            resolution: The side taken.
        """
        self.result.conflicts.append(Conflict(key, unit, description, resolution, self.choice(key) == "fail"))

    def choice(self, key: str) -> str:
        """The strategy for one conflict."""
        return self.resolutions.get(key, self.strategy)

    def resolve(self, key: str) -> str:
        """Picks a side for a conflict that cannot keep both."""
        return "theirs" if self.choice(key) == "theirs" else "ours"

    def import_node(self, e: Node) -> Node:
        """A copy of a node from theirs, marked as imported.

        Imported nodes' pointee ids give way to ours' when they collide.

        Args:
            e: The node to copy (and every node under it).

        Returns:
            The copy.
        """
        c = e.clone()
        self.imported.update(c.iter())
        return c

    def set_ident(self, e: Node, ident: dict[str, str]) -> None:
        """Records which track on each side a merged track element stands for.

        Args:
            e: The merged track's element.
            ident: Side to track id.
        """
        self.idents[e] = ident  # a dict keeps the first insertion's place

    def pop_ident(self, e: Node) -> dict[str, str] | None:
        """Forgets a merged track element's sides.

        Args:
            e: The merged track's element.

        Returns:
            Its side-to-id map, or None when it had none.
        """
        return self.idents.pop(e, None)

    def ident_of(self, t: Track) -> dict[str, str]:
        """Which track on each side a track stands for.

        Args:
            t: A track of the merged set (or of a side).

        Returns:
            Side to track id.
        """
        if t.elem in self.idents:
            return self.idents[t.elem]
        return self.ident_for(t.id)

    def track_fp(self, t: Track | None) -> str:
        """The track identity for 3-way decisions. Empty clip slots are left
        out so adding/removing a scene on one side does not modify every
        track."""
        if t is None:
            return NONE
        fp = self.fp_mem.get(t.elem)
        if fp is not None:
            return fp
        parts = [fingerprint(t.elem, *TRACK_SKIP)]
        for seq in ("MainSequencer", "FreezeSequencer"):
            slots = t.elem.find(f"DeviceChain/{seq}/ClipSlotList")
            if slots is None:
                continue
            for i, slot in enumerate(slots.children):
                v = slot.find("ClipSlot/Value")
                if v is not None and v.children:
                    parts.append(f"{seq}[{i}]={fingerprint(slot)}")
        fp = "|".join(parts)
        self.fp_mem[t.elem] = fp
        return fp

    def track(self, side: str, id: str) -> Track | None:
        """A side's track by id.

        Args:
            side: ``base``, ``ours`` or ``theirs``.
            id: The track's id on that side.

        Returns:
            The track, or None when that side has no such track.
        """
        return self.by_id[side].get(id)

    def ident_for(self, tid: str) -> dict[str, str]:
        """Ids are only a shared identity when the track existed in base; two
        tracks created independently on each side can share an id by chance."""
        ident: dict[str, str] = {}
        o, b, t = self.track("ours", tid), self.track("base", tid), self.track("theirs", tid)
        if o is not None:
            ident["ours"] = tid
        if b is not None:
            ident["base"] = tid
        if t is not None and (b is not None or o is None or self.track_fp(o) == self.track_fp(t)):
            ident["theirs"] = tid
        return ident

    def new_track_id(self) -> str:
        """A track id no side uses yet (for theirs' new tracks whose id ours took)."""
        id = str(self.next_track_id)
        self.next_track_id += 1
        return id

    # --- steps ---

    def merge_globals(self) -> None:
        """Merges the set-wide sections (main track, transport, locators, scenes, grooves).

        Each section is taken whole from the side that changed it; a section both
        changed is a conflict. Pre/post send settings are skipped here: they're
        rebuilt with the sends.
        """
        for sec in GLOBAL_SECTIONS:
            if sec.name == "sends_pre":
                continue  # rebuilt from the merged return tracks
            decision = three_way(section_fingerprint(self.base, sec), section_fingerprint(self.ours, sec),
                                 section_fingerprint(self.theirs, sec))
            if decision == "conflict":
                key = "section:" + sec.name
                decision = self.resolve(key)
                self.conflict(key, sec.name, "changed on both sides", decision)
            elif decision == "theirs":
                self.log(f"{sec.name}: took theirs")
            if decision == "theirs":
                ls = self.merged.live_set()
                mine, their = section_elems(self.merged, sec), section_elems(self.theirs, sec)
                for path, a, b in zip(sec.paths, mine, their, strict=True):
                    if a is None or b is None:
                        # (R3V stops here: a set from another Live may lack one.)
                        self.log(f"{sec.name}: {'yours' if a is None else 'theirs'} has no {path}, kept as it was")
                        continue
                    _replace_at(ls, a, self.import_node(b))

    def merge_tracks(self) -> None:
        """Merges the tracks: added, deleted and changed on either side.

        A track both sides changed is merged setting by setting (DeepMerger) when it
        can be, else it's a conflict on the whole track; a track one side deleted
        and the other changed is a conflict too. Theirs' new tracks whose id ours
        also used get a fresh id.
        """
        tracks_elem = self.merged.tracks_elem()
        merged_by_id: dict[str, Node] = {}
        t: Track | None  # (a track of one side; below, of each side in turn)
        # The merged set starts as a copy of ours: note which side's track each element is.
        for t in self.merged.tracks():
            merged_by_id[t.id] = t.elem
            self.set_ident(t.elem, self.ident_for(t.id))

        # Tracks theirs created with an id ours also used for a different new
        # track get a fresh id. Known up front so references inside every
        # imported theirs track can be rewritten at copy time.
        for t in self.theirs.tracks():
            tid = t.id
            if self.track("base", tid) is None:
                o = self.track("ours", tid)
                if o is not None and self.track_fp(o) != self.track_fp(t):
                    self.theirs_renumber[tid] = self.new_track_id()

        # theirs track id -> merged element representing it (for placement)
        placed = {tid: e for tid, e in merged_by_id.items() if "theirs" in self.idents[e]}
        theirs_order = [t.id for t in self.theirs.tracks()]

        # A track only theirs has goes right after the nearest track before it in theirs'
        # order that's already placed (at the top when there's none).
        def insert_after_theirs_neighbour(tid: str, e: Node) -> None:
            kids = tracks_elem.children
            idx = 0
            pos = theirs_order.index(tid) if tid in theirs_order else -1
            for k in range(pos - 1, -1, -1):
                p = placed.get(theirs_order[k])
                if p is not None:
                    i = tracks_elem.index_of(p)
                    if i >= 0:
                        idx = i + 1
                        break
            # Tracks ours added at the same spot come first.
            while idx < len(kids) and _only(self.idents.get(kids[idx], {}), "ours"):
                idx += 1
            tracks_elem.insert(idx, e)
            placed[tid] = e

        # A copy of theirs' track for the merged set, its group and routing ids
        # changed to the new ids its renumbered tracks get.
        def import_theirs(tid: str) -> Node:
            e = self.import_node(self.by_id["theirs"][tid].elem)
            g = e.child("TrackGroupId")
            if g is not None and g.attr("Value") in self.theirs_renumber:
                g.set("Value", self.theirs_renumber[g.attr("Value")])
            # routing targets name a track by its id ("...Track.<id>...")
            for target in e.iter("Target"):
                v = target.attr("Value")
                m = ROUTING_TRACK_RE.search(v)
                if m and m.group(1) in self.theirs_renumber:
                    target.set("Value", v[: m.start(1)] + self.theirs_renumber[m.group(1)] + v[m.end(1) :])
            return e

        # Adds theirs' track: under a new id with a name suffix when it's a conflict
        # copy (rename), next to ours' copy (after) or where theirs has it.
        def add_theirs(tid: str, rename: str, after: Node | None) -> None:
            e = import_theirs(tid)
            if rename:
                new_id = self.new_track_id()
            else:
                new_id = self.theirs_renumber.get(tid, tid)
            e.set("Id", new_id)
            if rename:
                # EffectiveName is derived by Live; an empty UserName means auto-named.
                user, eff = e.need("Name/UserName"), e.need("Name/EffectiveName")
                name = user.attr("Value") or AUTO_NUMBER_RE.sub("", eff.attr("Value"))
                user.set("Value", name + rename)
                eff.set("Value", name + rename)
            if after is not None:
                # A conflict copy sits next to ours' track, in the same group/output.
                for p in PLACEMENT_PATHS:
                    _replace_child(e, p, after.need(p).clone())
            self.set_ident(e, {"theirs": tid})
            merged_by_id[new_id] = e
            if after is not None:
                tracks_elem.insert(tracks_elem.index_of(after) + 1, e)
            else:
                insert_after_theirs_neighbour(tid, e)

        def replace_with_theirs(tid: str) -> None:
            old = merged_by_id[tid]
            n = import_theirs(tid)
            _replace_at(tracks_elem, old, n)
            # As R3V: the new element goes to the end of the ident order.
            self.set_ident(n, self.pop_ident(old) or {})
            merged_by_id[tid] = n
            placed[tid] = n

        def remove(tid: str) -> None:
            e = merged_by_id.pop(tid)
            tracks_elem.remove(e)
            self.pop_ident(e)

        # Every track on any side, in the order ours, theirs, base (each once).
        all_ids = list(dict.fromkeys(t.id for side in ("ours", "theirs", "base") for t in self.sides[side].tracks()))

        for tid in all_ids:
            b, o, t = self.track("base", tid), self.track("ours", tid), self.track("theirs", tid)
            # ours, theirs or conflict (a missing track has its own fingerprint)
            decision = three_way(self.track_fp(b), self.track_fp(o), self.track_fp(t))
            any_ = t or o or b
            assert any_ is not None  # (tid is a track of one of the sides)
            label = f'{any_.kind} "{any_.name}"'

            # Ours wins (theirs left it as it was, or both did the same): the copy of ours
            # already has it.
            if decision == "ours":
                if o is not None and b is not None and self.track_fp(o) != self.track_fp(b):
                    self.log(f"{label}: kept ours")
                continue
            # Only theirs changed it: delete, add or replace it as theirs did.
            if decision == "theirs":
                if t is None:
                    remove(tid)
                    self.log(f"{label}: removed (deleted in theirs)")
                elif o is None:
                    add_theirs(tid, "", None)
                    self.log(f"{label}: added from theirs")
                else:
                    replace_with_theirs(tid)
                    self.log(f"{label}: took theirs")
                continue

            # conflict
            if b is None:
                # Both sides created a track that happens to share an id.
                add_theirs(tid, "", None)
                self.log(f"{label}: added from theirs (id {tid} also used by ours, renumbered)")
                continue
            what = "modified on both sides"
            if self.deep and o is not None and t is not None:
                # Both changed it: merge inside, value by value; a conflict
                # only where both set the same value differently.
                # A whole-track choice (or "both": two copies) decides it as
                # one unit; otherwise each setting both changed is decided on
                # its own ("track:<id>/<setting>").
                whole = self.resolutions.get("track:" + tid) or ("both" if self.strategy == "both" else "")
                prefix = f"track:{tid}/"
                dm = DeepMerger(self.import_node, DEEP_SKIP,
                                {k[len(prefix):]: v for k, v in self.resolutions.items() if k.startswith(prefix)},
                                self.strategy if self.strategy in ("ours", "theirs") else "")
                try:
                    n = None if whole else dm.merge(b.elem, o.elem, t.elem)  # a whole-track choice skips the deep merge
                except ValueConflict as vc:
                    # name the part when it's below the track itself
                    what = f"both changed {vc}" if str(vc) and vc.path[1:] else what
                # The deep merge worked: its result replaces ours' copy, and each
                # setting both changed is reported as a conflict, with how it went.
                if n is not None:
                    old = merged_by_id[tid]
                    _replace_at(tracks_elem, old, n)
                    self.set_ident(n, self.pop_ident(old) or {})
                    merged_by_id[tid] = n
                    if tid in placed:
                        placed[tid] = n
                    self.log(f"{label}: merged (changes on both sides)")
                    for c in dm.clashes:
                        self.result.conflicts.append(Conflict(
                            prefix + c.key, label, f"both changed {c.setting}",
                            {"ours": "kept ours", "theirs": "took theirs"}.get(c.choice, "unresolved (kept ours)"),
                            not c.choice, c.setting, c.ours, c.theirs))
                    continue
            # No deep merge (one side deleted it, or the sides can't be matched inside):
            # a conflict on the whole track.
            if o is None:
                what = "deleted in ours, modified in theirs"
            elif t is None:
                what = "modified in ours, deleted in theirs"
            key = "track:" + tid
            choice = self.choice(key)
            if choice == "theirs":
                if t is None:
                    remove(tid)
                elif o is None:
                    add_theirs(tid, "", None)
                else:
                    replace_with_theirs(tid)
                self.conflict(key, label, what, "theirs")
            # both: theirs added beside ours as a copy; restored when ours deleted it;
            # nothing to add when theirs deleted it.
            elif choice == "both":
                if o is not None and t is not None:
                    add_theirs(tid, " [theirs]", merged_by_id[tid])
                    self.conflict(key, label, what, "kept both (theirs added as a copy)")
                elif o is None:
                    add_theirs(tid, "", None)
                    self.conflict(key, label, what, "restored theirs")
                else:
                    self.conflict(key, label, what, "kept ours")
            elif choice == "ours":
                self.conflict(key, label, what, "kept ours")
            else:
                self.conflict(key, label, what, "unresolved (kept ours)")

    def merge_placement(self) -> None:
        """Merges group membership and output routing separately from the
        track body."""
        for e, ident in list(self.idents.items()):
            if not ("base" in ident and "ours" in ident and "theirs" in ident):
                continue
            src = {side: self.by_id[side][ident[side]].elem for side in ("base", "ours", "theirs")}
            decision = three_way(_placement_fp(src["base"]), _placement_fp(src["ours"]), _placement_fp(src["theirs"]))
            label = f'{e.tag} "{Track(e).name}"'
            if decision == "conflict":
                key = "placement:" + ident["ours"]
                decision = self.resolve(key)
                self.conflict(key, label + " placement", "group/output changed on both sides", decision)
            elif decision == "theirs" and _placement_fp(src["theirs"]) != _placement_fp(src["ours"]):
                self.log(f"{label}: took theirs' group/output")
            donor = src[decision]
            if _placement_fp(donor) != _placement_fp(e):
                for p in PLACEMENT_PATHS:
                    _replace_child(e, p, donor.need(p).clone())
                if decision == "theirs":
                    g = e.need("TrackGroupId")
                    if g.attr("Value") in self.theirs_renumber:
                        g.set("Value", self.theirs_renumber[g.attr("Value")])

    def fix_references(self) -> None:
        """Ungroups tracks whose group is gone and reports routing to removed
        tracks."""
        tracks = self.merged.tracks()
        ids = {t.id for t in tracks}
        groups = {t.id for t in tracks if t.kind == "GroupTrack"}
        for t in tracks:
            g = t.elem.child("TrackGroupId")
            if g is not None and g.attr("Value") != "-1" and g.attr("Value") not in groups:
                self.log(f'track "{t.name}": group {g.attr("Value")} no longer exists, ungrouped')
                g.set("Value", "-1")
                # Live routes former group members to the main output.
                out = t.elem.find("DeviceChain/AudioOutputRouting")
                if out is not None and out.val("Target", "") == "AudioOut/GroupTrack":
                    for tag, v in (("Target", "AudioOut/Main"), ("UpperDisplayString", "Master")):
                        n = out.child(tag)
                        if n is not None:
                            n.set("Value", v)
            for target in t.elem.iter("Target"):
                m = ROUTING_TRACK_RE.search(target.attr("Value"))
                if m and m.group(1) not in ids:
                    self.log(f'track "{t.name}": routing {target.attr("Value")} points to a removed track')

    def merge_order(self) -> None:
        """3-way merges track order, then keeps groups contiguous and returns
        last."""
        tracks_elem = self.merged.tracks_elem()
        current = list(tracks_elem.children)
        orders = {name: [t.id for t in s.tracks()] for name, s in self.sides.items()}
        # Only tracks every side has count for the order: adding or removing a track
        # isn't a reorder.
        in_all = {tid for tid in orders["base"] if tid in orders["ours"] and tid in orders["theirs"]}

        def filt(o: list[str]) -> str:
            return ",".join(tid for tid in o if tid in in_all)

        ob, oo, ot = filt(orders["base"]), filt(orders["ours"]), filt(orders["theirs"])
        decision = three_way(ob, oo, ot)
        if decision == "conflict":
            decision = self.resolve("order")
            self.conflict("order", "track order", "reordered on both sides", decision)
        if decision == "theirs" and ot != oo:
            self.log("track order: took theirs")
            rank = {tid: i for i, tid in enumerate(orders["theirs"])}
            # Tracks theirs has, in theirs' order (ours-only ones are slotted in next).
            ordered = [e for e in current if "theirs" in self.idents.get(e, {})]
            ordered.sort(key=lambda e: rank.get(self.idents[e]["theirs"], 0))  # stable
            # Ours-only tracks stay right after their previous neighbour in ours' layout.
            for i, e in enumerate(current):
                if _node_index(ordered, e) >= 0:
                    continue
                at = 0
                for k in range(i - 1, -1, -1):
                    p = _node_index(ordered, current[k])
                    if p >= 0:
                        at = p + 1
                        break
                ordered.insert(at, e)
            current = ordered

        # Group members follow their group track contiguously; returns go last.
        groups = {e.attr("Id") for e in current if e.tag == "GroupTrack"}
        children: dict[str, list[Node]] = {}
        roots = []
        for e in current:
            if e.tag == "ReturnTrack":
                continue
            gid = Track(e).group_id
            if gid in groups:
                children.setdefault(gid, []).append(e)
            else:
                roots.append(e)
        final: list[Node] = []

        # A track, then its group's members after it (nested groups too).
        def emit(e: Node) -> None:
            final.append(e)
            if e.tag == "GroupTrack":
                for c in children.get(e.attr("Id"), []):
                    emit(c)

        for e in roots:
            emit(e)
        final += [e for e in current if e.tag == "ReturnTrack"]
        tracks_elem.children = final
        retail(tracks_elem)

    def rebuild_sends(self) -> None:
        """Rebuilds every track's sends to match the merged return tracks.

        Each (track, return) send is merged on its own, three-way.
        """
        returns = [t for t in self.merged.tracks() if t.kind == "ReturnTrack"]
        side_returns = {name: [t.id for t in s.tracks() if t.kind == "ReturnTrack"] for name, s in self.sides.items()}

        # A track's send to a return on one side: sends are kept in the order of the
        # return tracks, so the return's place among them finds it.
        def holder(side: str, tident: dict[str, str], rident: dict[str, str]) -> Node | None:
            if side not in tident or side not in rident:
                return None
            r = rident[side]
            if r not in side_returns[side]:
                return None
            idx = side_returns[side].index(r)
            holders = self.by_id[side][tident[side]].elem.find_all("DeviceChain/Mixer/Sends/TrackSendHolder")
            return holders[idx] if idx < len(holders) else None

        # Any send in any set, to make a new one from: a track one side added has
        # no send on the other side to a return that side added.
        template = None
        for s in (self.merged, self.base, self.ours, self.theirs):
            hs = s.root.iter("TrackSendHolder")
            if hs:
                template = hs[0]
                break

        def fp(h: Node | None) -> str:
            return NONE if h is None else fingerprint(h)

        for t in self.merged.tracks():
            sends = t.elem.find("DeviceChain/Mixer/Sends")
            if sends is None:
                continue
            tident = self.ident_of(t)
            holders = []
            for r in returns:
                rident = self.ident_of(r)
                hb, ho, ht = holder("base", tident, rident), holder("ours", tident, rident), holder("theirs", tident, rident)
                decision = three_way(fp(hb), fp(ho), fp(ht))
                if decision == "conflict":
                    key = f"send:{t.id}:{r.id}"
                    decision = self.resolve(key)
                    self.conflict(key, f'send "{t.name}" -> "{r.name}"', "changed on both sides", decision)
                chosen = ht if decision == "theirs" else ho  # None: the chosen side has no such send
                if chosen is None and decision == "ours" and ho is None:
                    chosen = ht  # track or return unknown to ours: theirs is the only source
                # theirs' send is copied into the merged set; ours' is cloned; with neither,
                # a new send at its lowest value (off)
                if chosen is not None and chosen is ht:
                    h = self.import_node(chosen)
                elif chosen is not None:
                    h = chosen.clone()
                else:
                    if template is None:
                        raise ValueError("no send in any of the sets to make one from")
                    h = self.import_node(template)
                    send = h.need("Send")
                    send.need("Manual").set("Value", send.val("MidiControllerRange/Min", ""))
                holders.append(h)
            # sends are numbered by position
            for i, h in enumerate(holders):
                h.set("Id", str(i))
            sends.children = holders
            retail(sends)

        # SendsPre: one pre/post-fader flag per return, in the returns' order; each
        # return's flag comes from the side it came from.
        sends_pre = self.merged.live_set().child("SendsPre")
        if sends_pre is None:
            return
        values = []
        for r in returns:
            rident = self.ident_of(r)
            side = "ours" if "ours" in rident else "theirs"
            order = side_returns[side]
            idx = order.index(rident[side]) if rident.get(side) in order else -1
            src = self.sides[side].live_set().child("SendsPre")
            if src is not None and 0 <= idx < len(src.children):
                values.append(src.children[idx].attr("Value"))
            else:
                values.append("false")
        tmpl = sends_pre.children[0] if sends_pre.children else Node("SendPreBool")
        pre = []
        for i, v in enumerate(values):
            e = tmpl.clone()
            e.set("Id", str(i))
            e.set("Value", v)
            pre.append(e)
        sends_pre.children = pre
        retail(sends_pre)

    def fit_clip_slots(self) -> None:
        """Makes every track's clip slots match the merged scenes.

        Missing slots are added empty, empty extra ones dropped, and slots
        renumbered; a track with clips in scenes that no longer exist is logged.
        """
        scenes = self.merged.scene_count()
        # An empty clip slot and a group track's slot, from any set, to add slots from.
        empty = group_slot = None
        for s in (self.merged, self.ours, self.theirs, self.base):
            for cs in s.root.iter("ClipSlot"):
                v = cs.find("ClipSlot/Value")
                if v is not None and not v.children:
                    empty = cs
                    break
            if empty is not None:
                break
        for s in (self.merged, self.ours, self.theirs, self.base):
            gs = s.root.iter("GroupTrackSlot")
            if gs:
                group_slot = gs[0]
                break
        for t in self.merged.tracks():
            if t.kind == "GroupTrack":
                slots = t.elem.child("Slots")
                # a group track's slots: one per scene, nothing to keep
                if group_slot is not None and slots is not None:
                    while len(slots.children) < scenes:
                        slots.append(group_slot.clone())
                    del slots.children[scenes:]
                    for i, slot in enumerate(slots.children):
                        slot.set("Id", str(i))
                    retail(slots)
            if t.kind == "ReturnTrack":
                continue
            for seq in ("MainSequencer", "FreezeSequencer"):
                slots = t.elem.find(f"DeviceChain/{seq}/ClipSlotList")
                if slots is None or len(slots.children) == scenes:
                    continue
                while len(slots.children) < scenes and empty is not None:
                    slots.append(empty.clone())
                # extra slots are dropped only while empty: a clip is never thrown away
                while len(slots.children) > scenes and _empty_slot(slots.children[-1]):
                    slots.children.pop()
                if len(slots.children) != scenes:
                    self.log(f'track "{t.name}": has clips in scenes that no longer exist')
                for i, cs in enumerate(slots.children):
                    cs.set("Id", str(i))
                retail(slots)

    def renumber_pointees(self) -> None:
        """Gives imported pointees whose id ours already uses a fresh id.

        Automation and modulation references inside the same unit follow the new
        ids, and NextPointeeId is moved past the highest one used.
        """
        all_ = self.merged.pointee_elements()
        used: set[str] = set()
        # Ids ours' elements use are kept; ids from theirs that clash are renumbered
        # from past the highest id any side uses.
        next_id = max(self.ours.next_pointee_id() - 1, self.theirs.next_pointee_id() - 1)
        for e in all_:
            if e not in self.imported:
                used.add(e.attr("Id"))
            next_id = max(next_id, atoi(e.attr("Id"))[0])
        next_id += 1

        # The unit (track, main track, ...) each element is in: references to a
        # pointee are only rewritten inside its own unit.
        unit_of: dict[Node, Node] = {}
        for u in units(self.merged):
            for e in u.iter():
                unit_of[e] = u

        remaps: dict[Node, dict[str, str]] = {}  # in first-remap order
        renumbered = 0
        for e in all_:
            if e not in self.imported:
                continue
            old = e.attr("Id")
            if old in used:
                n = str(next_id)
                next_id += 1
                e.set("Id", n)
                renumbered += 1
                unit = unit_of.get(e)
                if unit is not None:
                    remaps.setdefault(unit, {})[old] = n
                old = n
            used.add(old)
        for u, mapping in remaps.items():
            # a reference to an id ours' own element in this unit uses stays: it points at ours'
            kept = {e.attr("Id") for e in u.iter() if e.has("Id") and is_pointee_tag(e.tag) and e not in self.imported}
            for ref in u.iter("PointeeId"):
                v = ref.attr("Value")
                if v in mapping and v not in kept:
                    ref.set("Value", mapping[v])
        if renumbered > 0:
            self.log(f"renumbered {renumbered} colliding automation/modulation target id(s)")
        self.merged.set_next_pointee_id(next_id)

    def drop_dangling_envelopes(self) -> None:
        """Drops automation envelopes whose target parameter is no longer in their unit."""
        for u in units(self.merged):
            local = local_pointee_ids(u)
            for parent in u.iter():
                for env in list(parent.children):
                    ref = env.find("EnvelopeTarget/PointeeId")
                    if ref is not None and ref.attr("Value") not in local:
                        parent.remove(env)
                        retail(parent)
                        self.log(f"{u.tag} {u.attr('Id')}: dropped automation for a removed parameter")

    def run(self) -> None:
        """Merges every unit, repairs the result, and validates it.

        The steps, in order: set-wide sections, tracks, placement, references,
        track order, sends, clip slots, pointee ids, dangling automation; then
        ``validate`` fills the result's issues.
        """
        self.merge_globals()
        self.merge_tracks()
        self.merge_placement()
        self.fix_references()
        self.merge_order()
        self.rebuild_sends()
        self.fit_clip_slots()
        self.renumber_pointees()
        self.drop_dangling_envelopes()
        self.result.issues = validate(self.merged)


def _empty_slot(cs: Node) -> bool:
    """Whether a clip slot holds no clip."""
    v = cs.find("ClipSlot/Value")
    return v is not None and not v.children


def _node_index(xs: list[Node], x: Node) -> int:
    """The position of a node in a list, by identity (not equality).

    Args:
        xs: The list.
        x: The node to find.

    Returns:
        Its index, or -1 when it isn't there.
    """
    for i, v in enumerate(xs):
        if v is x:
            return i
    return -1
