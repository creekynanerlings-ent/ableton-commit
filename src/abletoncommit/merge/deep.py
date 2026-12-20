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

from typing import Callable

from ..als.fingerprint import NOISE_ATTRS, NOISE_ELEMENTS, _keep_id, fingerprint
from ..als.xmltree import Node
from ..goconv import trim_space


# Steps of a path that say nothing to a musician.
_PLUMBING = frozenset({
    "DeviceChain", "Devices", "AutomationEnvelopes", "Envelopes", "Manual", "Automation",
    "ParametersListWrapper", "PluginDesc", "Vst3PluginInfo", "VstPluginInfo", "Preset",
    "Vst3Preset", "VstPreset", "MainSequencer", "Sample", "ArrangerAutomation", "ClipSlotList",
    "ClipSlot", "Value", "ParameterList", "ParameterValue", "Branches", "Chains",
})
_WORDS = {"AutomationEnvelope": "automation", "ProcessorState": "settings", "ControllerState": "settings",
          "Buffer": "settings", "Events": "points", "KeyTracks": "notes", "Notes": "notes",
          "WarpMarkers": "warp markers"}


class ValueConflict(Exception):
    """Both sides set one value differently; path says where. str() is for
    people: "Mixer › Volume", 'plug-in "Vital" › settings'."""

    def __init__(self, path: list[str]) -> None:
        self.path = path
        steps = []
        for p in path[1:]:  # path[0] is the track, named by the conflict
            if p.split(" ", 1)[0] in _PLUMBING:
                continue
            if p.startswith("PluginDevice "):
                p = "plug-in " + p[len("PluginDevice "):]
            p = _WORDS.get(p, p)
            if not steps or steps[-1] != p:
                steps.append(p)
        super().__init__(" › ".join(steps) or (path[0] if path else ""))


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
                 "PluginDesc/VstPluginInfo/PlugName", "Name"):
        n = e.find(path)
        if n is not None and n.get("Value"):
            return f'{e.tag} "{n.get("Value")}"'
    return e.tag


class DeepMerger:
    """One track's merge. imported marks nodes copied from theirs (their
    pointee ids yield to ours' later)."""

    def __init__(self, import_node: Callable[[Node], Node], skip: tuple[str, ...]) -> None:
        self.import_node = import_node
        self.skip = frozenset(skip)  # merged elsewhere: kept as ours has them
        self.memo: dict[int, str] = {}

    def fp(self, e: Node | None) -> str:
        if e is None:
            return "<none>"
        k = id(e)
        f = self.memo.get(k)
        if f is None:
            f = fingerprint(e)
            self.memo[k] = f
        return f

    def merge(self, b: Node, o: Node, t: Node) -> Node:
        """The merged copy of o (b base, t theirs); raises ValueConflict."""
        return self._node(b, o, t, [])

    def _node(self, b: Node, o: Node, t: Node, path: list[str]) -> Node:
        fb, fo, ft = self.fp(b), self.fp(o), self.fp(t)
        if fo == ft or ft == fb:
            return o.clone()
        if fo == fb:
            n = self.import_node(t)
            n.tail = o.tail
            return n
        here = path + [_label(o)]
        if not (b.tag == o.tag == t.tag) or o.tag in ATOMIC:
            raise ValueConflict(here)
        out = Node(o.tag, [list(a) for a in o.attrs], o.text, o.tail)
        self._attrs(b, o, t, out, here)
        tb, to, tt = trim_space(b.text), trim_space(o.text), trim_space(t.text)
        if to != tt and tt != tb:
            if to != tb:
                raise ValueConflict(here)
            out.text = t.text
        out.children = self._children(b, o, t, here)
        return out

    def _attrs(self, b: Node, o: Node, t: Node, out: Node, path: list[str]) -> None:
        names = list(dict.fromkeys([a[0] for a in o.attrs] + [a[0] for a in t.attrs]))
        for k in names:
            if k in NOISE_ATTRS or (k == "Id" and not _keep_id(o.tag)):
                continue
            vb, vo, vt = b.get(k), o.get(k), t.get(k)
            if vo == vt or vt == vb:
                continue
            if vo != vb:
                raise ValueConflict(path + [k] if k != "Value" else path)
            if vt is None:
                out.del_attr(k)
            else:
                out.set(k, vt)

    def _children(self, b: Node, o: Node, t: Node, path: list[str]) -> list[Node]:
        kb, ko, kt = _keys(b.children), _keys(o.children), _keys(t.children)
        if len(set(kb)) != len(kb) or len(set(ko)) != len(ko) or len(set(kt)) != len(kt):
            raise ValueConflict(path)  # ids repeat: no safe way to match
        mb, mo, mt = dict(zip(kb, b.children)), dict(zip(ko, o.children)), dict(zip(kt, t.children))

        merged: dict[Key, Node] = {}
        for k in list(dict.fromkeys(ko + kt + kb)):
            cb, co, ct = mb.get(k), mo.get(k), mt.get(k)
            tag = k[0]
            if tag in NOISE_ELEMENTS or tag in self.skip:
                if co is not None:
                    merged[k] = co.clone()
                continue
            if co is not None and ct is not None:
                if cb is None:  # both added the same key
                    if self.fp(co) != self.fp(ct):
                        raise ValueConflict(path + [_label(co)])
                    merged[k] = co.clone()
                else:
                    merged[k] = self._node(cb, co, ct, path)
            elif co is not None:  # theirs lacks it
                if cb is None:
                    merged[k] = co.clone()  # ours added it
                elif self.fp(co) != self.fp(cb):
                    raise ValueConflict(path + [_label(co)])  # ours changed what theirs removed
                # else: theirs removed it
            elif ct is not None:  # ours lacks it
                if cb is None:
                    n = self.import_node(ct)
                    merged[k] = n  # theirs added it
                elif self.fp(ct) != self.fp(cb):
                    raise ValueConflict(path + [_label(ct)])  # theirs changed what ours removed
                # else: ours removed it

        order = self._order(kb, ko, kt, merged, path)
        out = [merged[k] for k in order]
        # Indentation: between children as ours (or theirs, base) has it,
        # after the last one as ours' last.
        inner = next((s.children[0].tail for s in (o, t, b) if len(s.children) > 1), "")
        last = next((s.children[-1].tail for s in (o, t, b) if s.children), "")
        for i, n in enumerate(out):
            n.tail = last if i == len(out) - 1 else inner
        return out

    def _order(self, kb: list[Key], ko: list[Key], kt: list[Key], merged: dict[Key, Node],
               path: list[str]) -> list[Key]:
        """Ours' order, with what theirs added after its neighbour in theirs;
        theirs' order of the shared children when only theirs moved them."""
        common = [k for k in kb if k in merged and k in ko and k in kt]
        in_o = [k for k in ko if k in common]
        in_t = [k for k in kt if k in common]
        if in_t != common and in_o != common and in_o != in_t:
            raise ValueConflict(path + ["order"])
        base_seq = in_t if (in_o == common and in_t != common) else None
        order = [k for k in ko if k in merged]
        if base_seq is not None:  # theirs reordered: put shared ones in its order
            it = iter(base_seq)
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
