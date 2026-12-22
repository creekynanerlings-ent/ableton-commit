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
    """The file parses as XML but isn't a Live Set (no ``<LiveSet>``)."""
    pass


# How reading a set can fail: the file (OSError), its gzip (EOFError,
# zlib.error, BadGzipFile is an OSError) or its XML (XMLError, NotALiveSet:
# ValueErrors). Anything else is a bug, and must not pass for these.
UNREADABLE = (OSError, EOFError, zlib.error, ValueError)


def _gunzip(data: bytes) -> bytes:
    """The decompressed content of gzip data."""
    return gzip.decompress(data)


class LiveSet:
    """A Live Set's XML tree, and where it was loaded from.

    Attributes:
        root: The document's root node (``<Ableton>``).
        path: The file it was loaded from ("" when made in memory).
    """
    def __init__(self, root: Node, path: str = "") -> None:
        self.root = root
        self.path = path

    @classmethod
    def load(cls, path: str) -> LiveSet:
        """Reads a ``.als`` file.

        Args:
            path: The file's path.

        Returns:
            The set.

        Raises:
            ValueError: It isn't gzip, isn't XML, or isn't a Live Set (the message
                names the file).
        """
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
        """A set from its (decompressed) XML.

        Args:
            data: The XML bytes.

        Returns:
            The set.

        Raises:
            NotALiveSet: The XML has no ``<LiveSet>``.
        """
        root = xmltree.parse(data)
        if root.child("LiveSet") is None:
            raise NotALiveSet("not a Live Set: missing <LiveSet>")
        return cls(root)

    def xml(self) -> bytes:
        """The set's XML, byte for byte as Live wrote it when the tree is untouched."""
        return xmltree.serialize(self.root)

    def gzip(self) -> bytes:
        """The compressed .als payload (deterministic: no mtime or name)."""
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=6, mtime=0, filename="") as z:
            z.write(self.xml())
        return buf.getvalue()

    def save(self, path: str) -> None:
        """Writes the set as a ``.als`` file, whole or not at all.

        Args:
            path: Where to write it.
        """
        # Whole or not at all: a set half written is a set lost.
        write_atomic(path, self.gzip())

    def clone(self) -> LiveSet:
        """An independent deep copy."""
        return LiveSet(self.root.clone(), self.path)

    # --- accessors ---

    def live_set(self) -> Node:
        """The ``<LiveSet>`` element."""
        return self.root.need("LiveSet")

    def creator(self) -> str:
        """The Live that saved the set (the root's Creator, e.g. ``Ableton Live 12.3.1``)."""
        return self.root.attr("Creator")

    def tempo(self) -> str:
        """The tempo, as written in the set ("" when it has none)."""
        return self.live_set().val("MainTrack/DeviceChain/Mixer/Tempo/Manual", "")

    def next_pointee_id(self) -> int:
        """The set's NextPointeeId: the next id free for an automation or modulation target."""
        return atoi(self.live_set().val("NextPointeeId", "0"))[0]

    def set_next_pointee_id(self, v: int) -> None:
        """Sets the set's NextPointeeId."""
        self.live_set().need("NextPointeeId").set("Value", str(v))

    def tracks_elem(self) -> Node:
        """The ``<Tracks>`` element."""
        return self.live_set().need("Tracks")

    def tracks(self) -> list[Track]:
        """The set's tracks (MIDI, audio, group and return), in order."""
        return [Track(e) for e in self.tracks_elem().children if e.tag in TRACK_TAGS]

    def track_by_id(self) -> dict[str, Track]:
        """The set's tracks by their Id."""
        return {t.id: t for t in self.tracks()}

    def scene_count(self) -> int:
        """How many scenes the set has."""
        return len(self.live_set().need("Scenes").children)

    def pointee_elements(self) -> list[Node]:
        """Every element with an Id that automation or modulation can point at."""
        return [e for e in self.root.iter() if e.has("Id") and is_pointee_tag(e.tag)]

    def sample_refs(self) -> list[SampleRef]:
        """Every sample the set refers to, as its file references say.

        Returns:
            One entry per SampleRef with a FileRef (a sample used twice is listed
            twice).
        """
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
        """The plugins the set uses, as name and format (e.g. ``Vital VST3``), sorted, each once."""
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
    """A sample a set refers to, as its FileRef records it.

    Attributes:
        path: The absolute path Live saved.
        relative_path: The path relative to RelativePathType's base.
        relative_path_type: What the relative path is relative to (Live's code:
            project, library, ...).
        pack: The Live Pack it comes from ("" when none).
        file_size: The size Live recorded.
        crc: The checksum Live recorded.
    """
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
    """A track of a set: a view on its element.

    Attributes:
        elem: The track's element (``<MidiTrack>``, ``<AudioTrack>``, ...).
    """
    __slots__ = ("elem",)

    def __init__(self, elem: Node) -> None:
        self.elem = elem

    @property
    def kind(self) -> str:
        """The track's kind: its element's tag (``MidiTrack``, ``AudioTrack``, ``GroupTrack``, ``ReturnTrack``)."""
        return self.elem.tag

    @property
    def id(self) -> str:
        """The track's Id (Live keeps it across saves)."""
        return self.elem.attr("Id")

    @property
    def name(self) -> str:
        """The name Live shows for the track."""
        return self.elem.val("Name/EffectiveName", "")

    @property
    def group_id(self) -> str:
        """The Id of the group track it's in (``-1`` when none)."""
        return self.elem.val("TrackGroupId", "-1")

    def devices(self) -> list[Node]:
        """The devices on the track, in order."""
        d = self.elem.find("DeviceChain/DeviceChain/Devices")
        return d.children if d is not None else []

    def device_names(self) -> list[str]:
        """The names of the devices on the track, in order."""
        return [device_label(d) for d in self.devices()]

    def clips(self) -> list[Clip]:
        """The track's clips: arrangement clips first, then session clips by slot.

        Returns:
            The clips (empty for a track with no sequencer, such as a return).
        """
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
    """A clip on a track.

    Attributes:
        kind: ``MidiClip`` or ``AudioClip``.
        name: Its name.
        start: Where it starts, in beats.
        end: Where it ends, in beats.
        location: ``arrangement``, or ``session[<slot>]`` for a session clip.
        elem: The clip's element.
    """
    kind: str
    name: str
    start: float
    end: float
    location: str  # "arrangement" | "session[<slot>]"
    elem: Node


def _new_clip(c: Node, location: str) -> Clip:
    """A Clip from a clip element.

    Args:
        c: The ``<MidiClip>`` or ``<AudioClip>`` element.
        location: Where it is (``arrangement`` or ``session[<slot>]``).

    Returns:
        The clip.
    """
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
