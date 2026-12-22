"""A semantic diff between two Live Sets. The unit of comparison is the track
(matched by track Id, which Live keeps stable across saves) plus a handful of
set-wide sections.

Ported from R3V internal/diff/diff.go (itself a port of R3V's Python
prototype): where the Go imitates Python (f"{x:g}", repr(float),
difflib.SequenceMatcher), this uses Python's own.
"""

from __future__ import annotations

import difflib
import math
from dataclasses import dataclass, field

from ..als.als import Clip, LiveSet, Track, device_label, is_pointee_tag
from ..als.fingerprint import NOISE_ATTRS, NOISE_ELEMENTS, fingerprint
from ..als.validate import repr_strings
from ..als.xmltree import Node
from ..goconv import atoi, parse_float, trim_space


@dataclass(frozen=True)
class Section:
    """A set-wide part of a Live Set compared as a whole."""

    name: str
    paths: tuple[str, ...]  # under <LiveSet>


GLOBAL_SECTIONS = (
    Section("main", ("MainTrack",)),
    Section("transport", ("Transport",)),
    Section("locators", ("Locators",)),
    Section("scenes", ("Scenes",)),
    Section("grooves", ("GroovePool",)),
    Section("sends_pre", ("SendsPre",)),
)


def section_elems(s: LiveSet, sec: Section) -> list[Node | None]:
    """A section's elements in a set.

    Args:
        s: The set.
        sec: The section.

    Returns:
        One element per path of the section (None where the set has none).
    """
    return [s.live_set().find(p) for p in sec.paths]


def section_fingerprint(s: LiveSet, sec: Section) -> str:
    """A section's content in a set as one fingerprint, for comparing it whole."""
    return "|".join(fingerprint(e) for e in section_elems(s, sec))


def leaves(e: Node) -> dict[str, str]:
    """Flattens a subtree to {path@attr: value}, skipping noise. Same-tag
    siblings are told apart by occurrence index."""
    out: dict[str, str] = {}
    stack = [(e, "")]
    while stack:
        node, prefix = stack.pop()
        counts: dict[str, int] = {}
        subs = []
        for c in node.children:
            if c.tag in NOISE_ELEMENTS:
                continue
            n = counts.get(c.tag, 0)
            counts[c.tag] = n + 1
            path = prefix + "/" + c.tag + (f"[{n}]" if n > 0 else "")
            for name, value in c.attrs:
                if name == "Id" or name in NOISE_ATTRS:
                    continue
                out[path + "@" + name] = value
            text = trim_space(c.text)
            if text:
                out[path + "#text"] = text
            subs.append((c, path))
        stack.extend(reversed(subs))
    return out


@dataclass
class TrackChange:
    """How one track differs between two sets.

    Attributes:
        track_id: The track's Id.
        name: Its name (in the newer set, when it's there).
        kind: Its kind (``MidiTrack``, ``AudioTrack``, ...).
        status: ``added``, ``removed`` or ``modified``.
        details: What changed, one line each (devices, clips, mixer, automation).
    """
    track_id: str
    name: str
    kind: str
    status: str  # "added" | "removed" | "modified"
    details: list[str] = field(default_factory=list)

    def weight(self) -> str:
        """How much the change matters, as ``diff.weight`` ranks it (e.g. arrangement, mix, tidy)."""
        from .weight import track_weight

        return track_weight(self)


@dataclass
class SetDiff:
    """What changed between two Live Sets.

    Attributes:
        global_changes: Set-wide changes, one line each (tempo, sections, main
            track automation).
        track_changes: The tracks added, removed or modified.
        order_changed: The tracks both sets have are in a different order.
    """
    global_changes: list[str] = field(default_factory=list)
    track_changes: list[TrackChange] = field(default_factory=list)
    order_changed: bool = False

    def empty(self) -> bool:
        """Whether nothing changed."""
        return not self.global_changes and not self.track_changes and not self.order_changed

    def render(self) -> str:
        """The diff as text, as ``dcm diff`` prints it.

        Returns:
            One line per change (``+`` added, ``-`` removed, ``~`` modified), each
            track's details indented under it; ``(no changes)`` when empty.
        """
        if self.empty():
            return "(no changes)"
        lines = ["~ " + g for g in self.global_changes]
        if self.order_changed:
            lines.append("~ track order changed")
        sym = {"added": "+", "removed": "-", "modified": "~"}
        for tc in self.track_changes:
            lines.append(f'{sym[tc.status]} {tc.kind} "{tc.name}" (id {tc.track_id})')
            lines += ["    " + x for x in tc.details]
        return "\n".join(lines)

    def weight(self) -> str:
        """The heaviest change in the set, as ``diff.weight`` ranks it."""
        from .weight import set_weight

        return set_weight(self)


def db_text(gain: str) -> str:
    """A gain (Live's linear volume) as people read it: "-6.0 dB"."""
    g = parse_float(gain)[0]
    if g > 0:
        return f"{20 * math.log10(g):+.1f} dB"
    return "-inf dB"


def _py_g(f: float) -> str:
    """A float as Python's ``{:g}`` writes it (as R3V's prototype printed clip times)."""
    return f"{f:g}"


def _mixer_details(a: Track, b: Track) -> list[str]:
    """What changed in a track's mixer: volume, pan, track on, solo, sends.

    Args:
        a: The track in the older set.
        b: The track in the newer set.

    Returns:
        One line per changed setting, old -> new.
    """
    out = []
    ma, mb = a.elem.find("DeviceChain/Mixer"), b.elem.find("DeviceChain/Mixer")
    va, vb = _val(ma, "Volume/Manual"), _val(mb, "Volume/Manual")
    if va != vb:
        out.append(f"mixer volume: {db_text(va)} -> {db_text(vb)}")
    for label, path in (("pan", "Pan/Manual"), ("track on", "Speaker/Manual"), ("solo", "SoloSink")):
        va, vb = _val(ma, path), _val(mb, path)
        if va != vb:
            out.append(f"mixer {label}: {va} -> {vb}")

    def sends(m: Node | None) -> list[str]:
        return [h.val("Send/Manual", "") for h in m.find_all("Sends/TrackSendHolder")] if m is not None else []

    sa, sb = sends(ma), sends(mb)
    if sa != sb:
        out.append(f"sends: {repr_strings(sa)} -> {repr_strings(sb)}")
    for label, path in (("audio out", "DeviceChain/AudioOutputRouting/Target"),
                        ("audio in", "DeviceChain/AudioInputRouting/Target"),
                        ("midi in", "DeviceChain/MidiInputRouting/Target")):
        va, vb = a.elem.val(path, ""), b.elem.val(path, "")
        if va != vb:
            out.append(f"routing {label}: {va} -> {vb}")
    return out


def _val(n: Node | None, path: str) -> str:
    """A value under a node, or "" when the node is missing."""
    return n.val(path, "") if n is not None else ""


def opcodes(a: list[str], b: list[str]) -> list[tuple[str, int, int, int, int]]:
    """difflib's opcodes, no junk (as R3V's Go port of it)."""
    return [op for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()]


def _device_details(a: Track, b: Track) -> list[str]:
    """What changed in a track's devices.

    When devices were added, removed or reordered, only that is listed;
    otherwise each changed device lists the parameters that changed (or how many
    internal values did).

    Args:
        a: The track in the older set.
        b: The track in the newer set.

    Returns:
        One line per change.
    """
    da, dbs = a.devices(), b.devices()
    na, nb = a.device_names(), b.device_names()
    out: list[str] = []
    if na != nb:
        for tag, i1, i2, j1, j2 in opcodes(na, nb):  # the devices added and removed, by name, as difflib pairs them
            if tag in ("delete", "replace"):
                out += ["- device " + n for n in na[i1:i2]]
            if tag in ("insert", "replace"):
                out += ["+ device " + n for n in nb[j1:j2]]
        return out
    # The same devices in the same order: what changed inside each.
    for dev_a, dev_b, label in zip(da, dbs, na, strict=False):
        if fingerprint(dev_a) == fingerprint(dev_b):
            continue
        if dev_a.tag == "PluginDevice":
            out += _plugin_details(dev_a, dev_b, label)
            continue
        la, lb = leaves(dev_a), leaves(dev_b)  # every value in the device, by its path
        params: set[str] = set()
        changed = 0
        for k in sorted(la.keys() | lb.keys()):
            if la.get(k) == lb.get(k) and (k in la) == (k in lb):
                continue
            changed += 1
            if k.endswith("/Manual@Value"):  # a parameter's own value (Live's parameters keep it in Manual)
                params.add(k.split("/")[1])
        shown = sorted(params)
        if shown:
            text = ", ".join(shown[:6]) + (" ..." if len(shown) > 6 else "")
            out.append(f"~ device {label}: params {text}")
        elif changed > 0:
            out.append(f"~ device {label}: {changed} internal value(s) changed")
    return out


def _plugin_details(a: Node, b: Node, label: str) -> list[str]:
    """What changed in a plugin device: its exposed parameters and its opaque state.

    Args:
        a: The device in the older set.
        b: The device in the newer set.
        label: The device's label.

    Returns:
        One line per kind of change (``settings changed`` when neither shows it).
    """
    out = []

    def params(d: Node) -> dict[str, str]:
        return {p.val("ParameterName", ""): p.val("ParameterValue/Manual", "") for p in d.iter("PluginFloatParameter")}

    pa, pb = params(a), params(b)
    changed = sorted(k for k in pa.keys() | pb.keys() if pa.get(k) != pb.get(k) or (k in pa) != (k in pb))
    if changed:
        out.append(f"~ device {label}: exposed params {', '.join(changed[:6])}")

    def state(d: Node) -> list[str]:
        return [trim_space(e.text) for e in d.iter("Buffer")]

    if state(a) != state(b):
        out.append(f"~ device {label}: plugin state changed (opaque)")
    if not out:
        out.append(f"~ device {label}: settings changed")
    return out


CLIP_PARTS = {"Notes": "notes", "Fades": "fades", "Loop": "loop", "WarpMarkers": "warp markers",
              "Envelopes": "clip envelopes", "Name": "name", "Color": "color"}


def _clip_key(c: Clip) -> str:
    """A clip's sort and match key, written as R3V writes it (a Python tuple's str)."""
    # str() of the Python tuple R3V's prototype sorted by, as R3V writes it.
    return f"('{c.kind}', '{c.name}', '{c.location}', {c.start!r}, {c.end!r})"


def _clip_details(a: Track, b: Track) -> list[str]:
    """What changed in a track's clips: added, removed, and which parts of the rest.

    Args:
        a: The track in the older set.
        b: The track in the newer set.

    Returns:
        One line per clip.
    """
    ca = {_clip_key(c): c for c in a.clips()}
    cb = {_clip_key(c): c for c in b.clips()}
    out = []
    for k in sorted(ca):
        if k not in cb:
            c = ca[k]
            out.append(f'- clip "{c.name}" {c.location} {_py_g(c.start)}-{_py_g(c.end)}')
    for k in sorted(cb):
        if k not in ca:
            c = cb[k]
            out.append(f'+ clip "{c.name}" {c.location} {_py_g(c.start)}-{_py_g(c.end)}')
    for k in sorted(ca):
        if k not in cb:
            continue
        x, y = ca[k], cb[k]
        if fingerprint(x.elem) == fingerprint(y.elem):
            continue
        parts = []
        for child in y.elem.children:
            if fingerprint(x.elem.child(child.tag)) != fingerprint(child) and child.tag not in NOISE_ELEMENTS:
                parts.append(CLIP_PARTS.get(child.tag, child.tag))
        what = ", ".join(parts) or "content"
        out.append(f'~ clip "{y.name}" {y.location}: {what} changed')
    return out


def param_labels(unit: Node) -> dict[str, str]:
    """Pointee id -> label such as "Reverb: MixDirect" or "Mixer: Volume"."""
    labels: dict[str, str] = {}

    # Depth first in document order, as R3V: a later label for the same id wins.
    def walk(e: Node, owner: str) -> None:
        for c in e.children:
            o = owner
            if e.tag == "Devices":
                o = device_label(c)
            elif c.tag == "Mixer":
                o = "Mixer"
            elif c.tag == "TrackSendHolder":
                o = "Send " + chr(ord("A") + atoi(c.attr("Id"))[0])
            if c.has("Id") and is_pointee_tag(c.tag):
                labels[c.attr("Id")] = o + ": " + e.tag if o else e.tag
            walk(c, o)

    walk(unit, "")
    return labels


def envelopes(unit: Node | None) -> dict[str, str]:
    """Automated parameter label -> fingerprint of its automation."""
    out: dict[str, str] = {}
    if unit is None:
        return out
    labels = param_labels(unit)
    envs = unit.find("AutomationEnvelopes/Envelopes")
    if envs is None:
        return out
    for env in envs.children:
        pid = env.val("EnvelopeTarget/PointeeId", "")
        out[labels.get(pid, "target " + pid)] = fingerprint(env.child("Automation"))
    return out


def _automation_details(a: Node | None, b: Node | None) -> list[str]:
    """Automation envelopes added, removed and changed between two units.

    Args:
        a: The unit (track or main track) in the older set, or None.
        b: The unit in the newer set, or None.

    Returns:
        One line per envelope, by its parameter's label.
    """
    ea, eb = envelopes(a), envelopes(b)
    out = ["- automation " + k for k in sorted(ea) if k not in eb]
    out += ["+ automation " + k for k in sorted(eb) if k not in ea]
    out += ["~ automation " + k for k in sorted(ea) if k in eb and eb[k] != ea[k]]
    return out


def diff_tracks(a: Track, b: Track) -> list[str]:
    """What changed in a track both sets have.

    Args:
        a: The track in the older set.
        b: The track in the newer set.

    Returns:
        The changes, one line each (rename, group, devices, clips, mixer,
        automation); ``~ other changes`` when none of those shows it.
    """
    details = []
    # EffectiveName also changes when Live renumbers auto-named tracks; only a
    # UserName change is a rename.
    if a.elem.val("Name/UserName", "") != b.elem.val("Name/UserName", ""):
        details.append(f'renamed: "{a.name}" -> "{b.name}"')
    if a.group_id != b.group_id:
        details.append(f"group: {a.group_id} -> {b.group_id}")
    details += _device_details(a, b)
    details += _clip_details(a, b)
    details += _mixer_details(a, b)
    details += _automation_details(a.elem, b.elem)
    return details or ["~ other changes"]


def diff(a: LiveSet, b: LiveSet) -> SetDiff:
    """The semantic diff of two Live Sets.

    Args:
        a: The older set.
        b: The newer set.

    Returns:
        The set-wide changes, the tracks added, removed or modified (matched
        by Id), and whether their order changed.
    """
    d = SetDiff()
    if a.tempo() != b.tempo():
        d.global_changes.append(f"tempo: {a.tempo()} -> {b.tempo()}")
    for sec in GLOBAL_SECTIONS:
        if sec.name == "main" and a.tempo() != b.tempo():
            continue
        if section_fingerprint(a, sec) != section_fingerprint(b, sec):
            d.global_changes.append(sec.name + " changed")
    d.global_changes += ["main track " + x for x in _automation_details(a.live_set().child("MainTrack"),
                                                                       b.live_set().child("MainTrack"))]
    ta, tb = a.track_by_id(), b.track_by_id()
    for t in a.tracks():
        if t.id not in tb:
            d.track_changes.append(TrackChange(t.id, t.name, t.kind, "removed"))
    for t in b.tracks():
        old = ta.get(t.id)
        if old is None:
            devs = ", ".join(t.device_names()) or "(none)"
            d.track_changes.append(TrackChange(t.id, t.name, t.kind, "added", ["devices: " + devs]))
        elif fingerprint(old.elem) != fingerprint(t.elem):
            d.track_changes.append(TrackChange(t.id, t.name, t.kind, "modified", diff_tracks(old, t)))
    ca = [t.id for t in a.tracks() if t.id in tb]
    cb = [t.id for t in b.tracks() if t.id in ta]
    d.order_changed = ca != cb
    return d
