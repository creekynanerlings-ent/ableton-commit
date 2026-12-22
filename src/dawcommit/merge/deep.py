"""Value-by-value 3-way merge inside one track.

R3V merges a set track by track: when both sides changed a track it is a
conflict, even if one moved the volume and the other a knob of an effect.
Here such a track is merged further down: the mixer, each device (an
Ableton effect, a plug-in), each parameter, clips and automation, matched
by tag and Id the way Live keeps them across saves. Only a value both sides
set differently is a conflict; the caller then falls back to the
track-level choice (yours, theirs, both).

What fingerprints ignore (what Live rewrites on every save, see
als.fingerprint) is ignored here too, and kept as ours has it.

A plug-in keeps its state in one binary chunk: two different changes to
the same plug-in are a conflict, a change on one side merges.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

from ..als.fingerprint import NOISE_ATTRS, NOISE_ELEMENTS, fingerprint, keeps_id
from ..als.xmltree import Node
from ..diff.diff import db_text
from ..goconv import trim_space

# Steps of a path that say nothing to a musician.
_PLUMBING = frozenset({
    "DeviceChain", "Devices", "AutomationEnvelopes", "Envelopes", "Manual", "Automation",
    "ParametersListWrapper", "PluginDesc", "Vst3PluginInfo", "VstPluginInfo", "Preset",
    "Vst3Preset", "VstPreset", "MainSequencer", "Sample", "ArrangerAutomation", "ClipSlotList",
    "ClipSlot", "Value", "ParameterList", "ParameterValue", "Branches", "Chains",
})
_PARAMS = ("PluginFloatParameter ", "PluginIntParameter ", "PluginBoolParameter ", "PluginEnumParameter ")
_WORDS = {"AutomationEnvelope": "automation", "ProcessorState": "settings", "ControllerState": "settings",
          "Buffer": "settings", "Events": "points", "KeyTracks": "notes", "Notes": "notes",
          "WarpMarkers": "warp markers"}


def human(path: list[str]) -> str:
    """A path for people: "Mixer › Volume", 'plug-in "Vital" › settings'.
    path[0] is the track, which the conflict names already."""
    steps: list[str] = []
    for p in path[1:]:
        if p.split(" ", 1)[0] in _PLUMBING:
            continue
        if p.startswith("PluginDevice "):
            p = "plug-in " + p[len("PluginDevice "):]
        elif p.startswith(_PARAMS) and '"' in p:
            p = p.split(" ", 1)[1].strip('"')  # a plug-in's parameter: its name
        p = _WORDS.get(p, p)
        if not steps or steps[-1] != p:
            steps.append(p)
    return " › ".join(steps) or (path[0] if path else "")


class ValueConflict(Exception):
    """The track can't be merged inside (its parts can't be matched up): it
    is one conflict, decided for the whole track."""

    def __init__(self, path: list[str]) -> None:
        self.path = path
        super().__init__(human(path))


@dataclass
class Clash:
    """One setting both sides set differently. key is stable for the same
    inputs (a path of tags and ids); pass it back with a choice."""
    key: str
    setting: str  # for people
    ours: str  # its value on each side, for people
    theirs: str
    choice: str = ""  # "ours" | "theirs" once decided


Key = tuple[str, str]

# Lists merged as one value: both sides changing one is a conflict. Their
# items (automation points, notes, warp markers) are kept in time order and
# depend on each other; mixing two edits could make a list Live won't load.
ATOMIC = frozenset({"Events", "KeyTracks", "WarpMarkers", "Notes"})

# Items whose identity is what they point at, not their Id: an automation
# lane is the control it automates.
TARGETED = frozenset({"AutomationEnvelope", "ClipEnvelope"})


def _keys(children: list[Node]) -> list[Key]:
    """Matches children across versions: by tag and Id where an Id is there
    (devices, clips, automation, parameters), else by tag and position among
    same-tag siblings."""
    seen: dict[str, int] = {}
    out: list[Key] = []
    for c in children:
        if c.tag in NOISE_ELEMENTS:
            out.append((c.tag, "~"))
            continue
        target = c.find("EnvelopeTarget/PointeeId") if c.tag in TARGETED else None
        id = c.get("Id")
        if target is not None and target.get("Value"):
            out.append((c.tag, ">" + target.attr("Value")))
        elif id is not None:
            out.append((c.tag, "#" + id))
        else:
            n = seen.get(c.tag, 0)
            seen[c.tag] = n + 1
            out.append((c.tag, "@" + str(n)))
    return out


def _label(e: Node) -> str:
    """A short name for a path step: a device or track's user name, else the tag."""
    for path in ("UserName", "Name/UserName", "PluginDesc/Vst3PluginInfo/Name",
                 "PluginDesc/VstPluginInfo/PlugName", "ParameterName", "Name"):
        n = e.find(path)
        if n is not None and n.get("Value"):
            return f'{e.tag} "{n.get("Value")}"'
    return e.tag


def _same(a: str | None, b: str | None) -> bool:
    """Equal values, numbers by value: Live re-saves 0.5011872 as
    0.501187205, which is no change."""
    if a == b:
        return True
    if a is None or b is None:
        return False
    try:
        x, y = float(a), float(b)
    except ValueError:
        return False
    return math.isfinite(x) and math.isfinite(y) and abs(x - y) <= 1e-6 * max(1.0, abs(x), abs(y))


def _step(k: Key) -> str:
    """One step of a clash key: the tag, with its Id or target when it has one."""
    tag, m = k
    if m.startswith("@"):
        return tag if m == "@0" else f"{tag}[{m[1:]}]"
    return tag + m  # Tag#3, AutomationEnvelope>15987


def _shown(value: str | None, path: list[str], attr: str) -> str:
    """A value as a musician reads it."""
    if value is None:
        return "removed"
    leafs = [p.split(" ", 1)[0] for p in path]
    if attr == "Value" and "Mixer" in leafs and ("Volume" in leafs or "Send" in leafs):
        return db_text(value)
    if attr == "Value" and "Mixer" in leafs and "Pan" in leafs:
        try:
            f = float(value)
        except ValueError:
            return value
        return "center" if abs(f) < 1e-6 else f"{abs(f) * 50:.0f}{'L' if f < 0 else 'R'}"
    if value in ("true", "false"):
        return "On" if value == "true" else "Off"
    try:  # (Live writes 1200.00012 for 1200)
        f = float(value)
        if math.isfinite(f):
            return f"{f:.6g}"
    except ValueError:
        pass
    return value if len(value) <= 24 else value[:21] + "…"


def _describe(n: Node | None) -> str:
    """What one side did to a part both changed, for people."""
    if n is None:
        return "removed"
    word = _WORDS.get(n.tag)
    return f"edited {word}" if word else f"changed {human(['', _label(n)]) or n.tag}"


def _added(n: Node) -> str:
    """What a side added, for people (``added clip``, ``added Reverb``, ...)."""
    return "added " + (_WORDS.get(n.tag) or human(["", _label(n)]) or n.tag)


class DeepMerger:
    """One track's merge. import_node copies a node from theirs (its pointee
    ids yield to ours' later). choices decide clashes by key; default
    ("ours" | "theirs" | "") decides the rest, "" leaving them as ours and
    recorded in clashes."""

    def __init__(self, import_node: Callable[[Node], Node], skip: tuple[str, ...],
                 choices: dict[str, str] | None = None, default: str = "") -> None:
        self.import_node = import_node
        self.skip = frozenset(skip)  # merged elsewhere: kept as ours has them
        self.choices = choices or {}
        self.default = default
        self.clashes: list[Clash] = []
        self.memo: dict[int, str] = {}

    def fp(self, e: Node | None) -> str:
        """An element's fingerprint (``<none>`` for None), remembered per element."""
        if e is None:
            return "<none>"
        k = id(e)
        f = self.memo.get(k)
        if f is None:
            f = fingerprint(e)
            self.memo[k] = f
        return f

    def merge(self, b: Node, o: Node, t: Node) -> Node:
        """The merged copy of o (b base, t theirs). Clashes are in
        self.clashes; raises ValueConflict when parts can't be matched."""
        return self._node(b, o, t, [], [])

    def _decide(self, key: list[str], path: list[str], ours: str, theirs: str) -> str:
        """Which side wins a clash: "ours" or "theirs" (recorded either way)."""
        k = "/".join(key)
        choice = self.choices.get(k) or self.default
        self.clashes.append(Clash(k, human(path), ours, theirs, choice if choice in ("ours", "theirs") else ""))
        return "theirs" if choice == "theirs" else "ours"

    def _take_theirs(self, o: Node, t: Node) -> Node:
        """Their element, brought into our set, with our whitespace after it."""
        n = self.import_node(t)
        n.tail = o.tail
        return n

    def _node(self, b: Node, o: Node, t: Node, path: list[str], key: list[str]) -> Node:
        """Merges one element changed on both sides.

        When only one side changed it, that side's is taken. Otherwise its
        attributes, text and children are merged in turn; an atomic element
        (ATOMIC) is decided whole.

        Args:
            b: The element in the base.
            o: The element in ours.
            t: The element in theirs.
            path: Where it is, for people.
            key: Where it is, for choices.

        Returns:
            The merged element.

        Raises:
            ValueConflict: The sides' tags differ, so it can't be merged here.
        """
        fb, fo, ft = self.fp(b), self.fp(o), self.fp(t)
        if fo == ft or ft == fb:
            return o.clone()
        if fo == fb:
            return self._take_theirs(o, t)
        here = path + [_label(o)]
        if not (b.tag == o.tag == t.tag):
            raise ValueConflict(here)
        if o.tag in ATOMIC:
            side = self._decide(key, here, _describe(o), _describe(t))
            return self._take_theirs(o, t) if side == "theirs" else o.clone()
        out = Node(o.tag, [list(a) for a in o.attrs], o.text, o.tail)
        self._attrs(b, o, t, out, here, key)
        tb, to, tt = trim_space(b.text), trim_space(o.text), trim_space(t.text)
        if to != tt and tt != tb:
            if to == tb or self._decide(key + [":text"], here, _describe(o), _describe(t)) == "theirs":
                out.text = t.text
        out.children = self._children(b, o, t, here, key)
        return out

    def _attrs(self, b: Node, o: Node, t: Node, out: Node, path: list[str], key: list[str]) -> None:
        """Merges an element's attributes into ``out`` (which starts as ours).

        Args:
            b: The element in the base.
            o: The element in ours.
            t: The element in theirs.
            out: The merged element; changed in place.
            path: Where it is, for people.
            key: Where it is, for choices.
        """
        names = list(dict.fromkeys([a[0] for a in o.attrs] + [a[0] for a in t.attrs]))
        for k in names:
            if k in NOISE_ATTRS or (k == "Id" and not keeps_id(o.tag)):
                continue
            vb, vo, vt = b.get(k), o.get(k), t.get(k)
            if _same(vo, vt) or _same(vt, vb):
                continue
            if not _same(vo, vb):
                where = path if k == "Value" else path + [k]
                if self._decide(key + ([] if k == "Value" else ["." + k]), where,
                                _shown(vo, path, k), _shown(vt, path, k)) == "ours":
                    continue
            if vt is None:
                out.del_attr(k)
            else:
                out.set(k, vt)

    def _children(self, b: Node, o: Node, t: Node, path: list[str], key: list[str]) -> list[Node]:
        """Merges an element's children, matched by tag and id.

        Children only one side added, changed or removed follow that side; a child
        both added or changed, or one changed and the other removed, is decided.

        Args:
            b: The element in the base.
            o: The element in ours.
            t: The element in theirs.
            path: Where it is, for people.
            key: Where it is, for choices.

        Returns:
            The merged children.

        Raises:
            ValueConflict: Ids repeat, so children can't be matched safely.
        """
        kb, ko, kt = _keys(b.children), _keys(o.children), _keys(t.children)
        if len(set(kb)) != len(kb) or len(set(ko)) != len(ko) or len(set(kt)) != len(kt):
            raise ValueConflict(path)  # ids repeat: no safe way to match
        mb, mo, mt = dict(zip(kb, b.children, strict=True)), dict(zip(ko, o.children, strict=True)), dict(zip(kt, t.children, strict=True))

        merged: dict[Key, Node] = {}
        # Every child of any side, matched by key (see _keys).
        for k in list(dict.fromkeys(ko + kt + kb)):
            cb, co, ct = mb.get(k), mo.get(k), mt.get(k)
            tag = k[0]
            if tag in NOISE_ELEMENTS or tag in self.skip:  # view state, or merged elsewhere: ours' as it is
                if co is not None:
                    merged[k] = co.clone()
                continue
            ck = key + [_step(k)]  # the key a choice for this child is given by
            if co is not None and ct is not None:
                if cb is None:  # both added the same key
                    if self.fp(co) == self.fp(ct) or \
                            self._decide(ck, path + [_label(co)], _added(co), _added(ct)) == "ours":
                        merged[k] = co.clone()
                    else:
                        merged[k] = self._take_theirs(co, ct)
                else:
                    merged[k] = self._node(cb, co, ct, path, ck)
            elif co is not None:  # theirs lacks it
                if cb is None or self.fp(co) == self.fp(cb):
                    if cb is None:
                        merged[k] = co.clone()  # ours added it; else theirs removed it
                elif self._decide(ck, path + [_label(co)], _describe(co), "removed") == "ours":
                    merged[k] = co.clone()  # ours changed what theirs removed: kept
            elif ct is not None:  # ours lacks it
                if cb is None:
                    merged[k] = self.import_node(ct)  # theirs added it
                elif self.fp(ct) != self.fp(cb) and \
                        self._decide(ck, path + [_label(ct)], "removed", _describe(ct)) == "theirs":
                    merged[k] = self.import_node(ct)  # theirs changed what ours removed: back
                # else: ours removed it

        order = self._order(kb, ko, kt, merged, path, key)
        out = [merged[k] for k in order]
        # Indentation: between children as ours (or theirs, base) has it,
        # after the last one as ours' last.
        inner = next((s.children[0].tail for s in (o, t, b) if len(s.children) > 1), "")
        last = next((s.children[-1].tail for s in (o, t, b) if s.children), "")
        for i, n in enumerate(out):
            n.tail = last if i == len(out) - 1 else inner
        return out

    def _order(self, kb: list[Key], ko: list[Key], kt: list[Key], merged: dict[Key, Node],
               path: list[str], key: list[str]) -> list[Key]:
        """Ours' order, with what theirs added after its neighbour in theirs;
        theirs' order of the shared children when only theirs moved them (or
        when both moved them and theirs is picked)."""
        common = [k for k in kb if k in merged and k in ko and k in kt]
        in_o = [k for k in ko if k in common]
        in_t = [k for k in kt if k in common]
        use_theirs = in_o == common and in_t != common
        if in_t != common and in_o != common and in_o != in_t:
            use_theirs = self._decide(key + [":order"], path + ["order"], "moved", "moved") == "theirs"
        order = [k for k in ko if k in merged]
        if use_theirs:  # put the shared ones in theirs' order
            it = iter(in_t)
            order = [next(it) if k in common else k for k in order]
        for i, k in enumerate(kt):
            if k not in merged or k in order:
                continue
            j = 0
            for p in reversed(kt[:i]):
                if p in order:
                    j = order.index(p) + 1
                    break
            order.insert(j, k)
        return order
