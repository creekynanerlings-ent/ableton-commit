"""Loads, inspects and saves Ableton Live Sets (.als).

An .als file is gzip-compressed XML. Loading and saving is byte-exact for
the XML: an untouched set saved back has the identical XML Live wrote. (The
gzip bytes are zlib's, not Go's: the same XML, a different file hash than
R3V would write.)

Ported from R3V internal/als/als.go and header.go.
"""

from __future__ import annotations

import gzip
import io
import zlib
from dataclasses import dataclass

from ..goconv import atoi, parse_float
from ..store.store import write_atomic
from . import xmltree
from .xmltree import Node

# The element tags of entries in LiveSet/Tracks.
TRACK_TAGS = frozenset({"MidiTrack", "AudioTrack", "GroupTrack", "ReturnTrack"})


def is_pointee_tag(tag: str) -> bool:
    """Whether an element's Id lives in the set-wide pointee space (see
    next_pointee_id). Automation/modulation targets and controller targets
    are referenced by EnvelopeTarget/PointeeId, so their ids must be unique
    across the whole set."""
    return tag.endswith("Target") or tag == "Pointee" or tag.startswith("ControllerTargets.")


class NotALiveSet(ValueError):
    pass


# How reading a set can fail: the file (OSError), its gzip (EOFError,
# zlib.error, BadGzipFile is an OSError) or its XML (XMLError, NotALiveSet:
# ValueErrors). Anything else is a bug, and must not pass for these.
UNREADABLE = (OSError, EOFError, zlib.error, ValueError)


def _gunzip(data: bytes) -> bytes:
    return gzip.decompress(data)


class LiveSet:
    def __init__(self, root: Node, path: str = "") -> None:
        self.root = root
        self.path = path

    @classmethod
    def load(cls, path: str) -> LiveSet:
        with open(path, "rb") as f:
            data = f.read()
        try:
            s = cls.from_gzip(data)
        except (OSError, EOFError, zlib.error, ValueError) as e:
            raise type(e)(f"{path}: {e}") if isinstance(e, ValueError) else ValueError(f"{path}: {e}") from e
        s.path = path
        return s

    @classmethod
    def from_gzip(cls, data: bytes) -> LiveSet:
        """Parses the bytes of an .als file."""
        return cls.from_xml(_gunzip(data))

    @classmethod
    def from_xml(cls, data: bytes) -> LiveSet:
        root = xmltree.parse(data)
        if root.child("LiveSet") is None:
            raise NotALiveSet("not a Live Set: missing <LiveSet>")
        return cls(root)

    def xml(self) -> bytes:
        return xmltree.serialize(self.root)

    def gzip(self) -> bytes:
        """The compressed .als payload (deterministic: no mtime or name)."""
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=6, mtime=0, filename="") as z:
            z.write(self.xml())
        return buf.getvalue()

    def save(self, path: str) -> None:
        # Whole or not at all: a set half written is a set lost.
        write_atomic(path, self.gzip())

    def clone(self) -> LiveSet:
        """An independent deep copy."""
        return LiveSet(self.root.clone(), self.path)

    # --- accessors ---

    def live_set(self) -> Node:
        return self.root.need("LiveSet")

    def creator(self) -> str:
        return self.root.attr("Creator")

    def tempo(self) -> str:
        return self.live_set().val("MainTrack/DeviceChain/Mixer/Tempo/Manual", "")

    def next_pointee_id(self) -> int:
        return atoi(self.live_set().val("NextPointeeId", "0"))[0]

    def set_next_pointee_id(self, v: int) -> None:
        self.live_set().need("NextPointeeId").set("Value", str(v))

    def tracks_elem(self) -> Node:
        return self.live_set().need("Tracks")

    def tracks(self) -> list[Track]:
        return [Track(e) for e in self.tracks_elem().children if e.tag in TRACK_TAGS]

    def track_by_id(self) -> dict[str, Track]:
        return {t.id: t for t in self.tracks()}

    def scene_count(self) -> int:
        return len(self.live_set().need("Scenes").children)

    def pointee_elements(self) -> list[Node]:
        return [e for e in self.root.iter() if e.has("Id") and is_pointee_tag(e.tag)]

    def sample_refs(self) -> list[SampleRef]:
        out = []
        for sr in self.root.iter("SampleRef"):
            fr = sr.child("FileRef")
            if fr is None:
                continue
            out.append(SampleRef(
                path=fr.val("Path", ""),
                relative_path=fr.val("RelativePath", ""),
                relative_path_type=fr.val("RelativePathType", ""),
                pack=fr.val("LivePackName", ""),
                file_size=fr.val("OriginalFileSize", ""),
                crc=fr.val("OriginalCrc", ""),
            ))
        return out

    def plugins(self) -> list[str]:
        return sorted({device_label(d) for d in self.root.iter("PluginDevice")})

    def plugin_refs(self) -> list[PluginRef]:
        """The plugins the set uses, each once."""
        seen = set()
        out = []
        for d in self.root.iter("PluginDevice"):
            desc = d.child("PluginDesc")
            if desc is None or not desc.children:
                continue
            info = desc.children[0]
            p = PluginRef(name=info.val("Name", ""), format=info.tag.removesuffix("PluginInfo"))
            if info.tag == "Vst3PluginInfo":
                p.format = "VST3"
                uids = info.iter("Uid")
                if uids:
                    p.uid = _vst3_uid(uids[0])
            elif info.tag == "VstPluginInfo":
                p.format = "VST"
                p.name = info.val("PlugName", "")
                p.uid = info.val("UniqueId", "")
                path = info.val("Path", "")
                if path:
                    p.file = path[max(path.rfind("/"), path.rfind("\\")) + 1 :]
            elif info.tag == "AuPluginInfo":
                p.format = "AU"
            if p.name == "":
                p.name = info.val("PlugName", "?")
            key = (p.format, p.uid, p.name)
            if key not in seen:
                seen.add(key)
                out.append(p)
        out.sort(key=lambda p: p.name.lower())
        return out

    def version(self) -> str:
        """The Live version that saved the set ("12.1.5"), from Creator."""
        c = self.creator()
        i = c.rfind(" ")
        return c[i + 1 :] if i >= 0 else c


@dataclass
class SampleRef:
    path: str
    relative_path: str
    relative_path_type: str
    pack: str
    file_size: str
    crc: str


@dataclass
class PluginRef:
    """A third-party plugin a set uses."""

    name: str  # as Live shows it
    format: str  # "VST3", "VST" (VST2) or "AU"
    # VST3: the class id as Live's plugin list writes it (8-4-4-4-12 hex);
    # VST2: its unique id (decimal).
    uid: str = ""
    file: str = ""  # VST2: the plugin's file name (e.g. "Serum_x64.dll")


def _vst3_uid(u: Node) -> str:
    """A VST3 class id stored as four 32-bit numbers, the way Live's plugin
    list writes it: 56535456-6974-6176-6974-616c00000000."""
    b = bytearray()
    for i in range(4):
        v, ok = atoi(u.val(f"Fields.{i}", "0"))
        if not ok:
            return ""
        b += (v & 0xFFFFFFFF).to_bytes(4, "big")
    h = b.hex()
    return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


# --- tracks, devices, clips ---


class Track:
    __slots__ = ("elem",)

    def __init__(self, elem: Node) -> None:
        self.elem = elem

    @property
    def kind(self) -> str:
        return self.elem.tag

    @property
    def id(self) -> str:
        return self.elem.attr("Id")

    @property
    def name(self) -> str:
        return self.elem.val("Name/EffectiveName", "")

    @property
    def group_id(self) -> str:
        return self.elem.val("TrackGroupId", "-1")

    def devices(self) -> list[Node]:
        d = self.elem.find("DeviceChain/DeviceChain/Devices")
        return d.children if d is not None else []

    def device_names(self) -> list[str]:
        return [device_label(d) for d in self.devices()]

    def clips(self) -> list[Clip]:
        out: list[Clip] = []
        seq = self.elem.find("DeviceChain/MainSequencer")
        if seq is None:
            return out
        for p in ("ClipTimeable/ArrangerAutomation/Events", "Sample/ArrangerAutomation/Events"):
            events = seq.find(p)
            if events is not None:
                out += [_new_clip(c, "arrangement") for c in events.children if c.tag in ("MidiClip", "AudioClip")]
        slots = seq.child("ClipSlotList")
        if slots is not None:
            for i, slot in enumerate(slots.children):
                value = slot.find("ClipSlot/Value")
                if value is not None:
                    out += [_new_clip(c, f"session[{i}]") for c in value.children if c.tag in ("MidiClip", "AudioClip")]
        return out


@dataclass
class Clip:
    kind: str
    name: str
    start: float
    end: float
    location: str  # "arrangement" | "session[<slot>]"
    elem: Node


def _new_clip(c: Node, location: str) -> Clip:
    start = parse_float(c.val("CurrentStart", "0"))[0]
    end = parse_float(c.val("CurrentEnd", "0"))[0]
    return Clip(kind=c.tag, name=c.val("Name", ""), start=start, end=end, location=location, elem=c)


def device_label(d: Node) -> str:
    """A human label: plugin name and format, or device class plus user
    preset name."""
    if d.tag == "PluginDevice":
        plugin = None
        info = d.child("PluginDesc")
        if info is not None and info.children:
            plugin = info.children[0]
        name = plugin.val("Name", "") if plugin is not None else ""
        if name == "" and plugin is not None:
            name = plugin.val("PlugName", "")
        if name == "":
            name = "?"
        fmt = plugin.tag.replace("PluginInfo", "") if plugin is not None else "Plugin"
        return f"{name} ({fmt})"
    user = d.val("UserName", "")
    if user:
        return d.tag + ' "' + user + '"'
    return d.tag


def creator_of(path: str) -> str:
    """The Live that last saved a set, e.g. "Ableton Live 12.3.1", reading
    only the start of the file. "" when it cannot tell."""
    try:
        with gzip.open(path, "rb") as z:
            head = z.read(2048).decode("utf-8", "replace")
    except (OSError, EOFError, zlib.error):
        return ""
    i = head.find("<Ableton ")
    if i < 0:
        return ""
    head = head[i:]
    end = head.find(">")
    if end > 0:
        head = head[:end]
    key = 'Creator="'
    j = head.find(key)
    if j < 0:
        return ""
    v = head[j + len(key) :]
    k = v.find('"')
    return v[:k] if k >= 0 else ""
