"""What a set looks like at a glance: its tracks as Live shows them in
Arrangement and Session view, without the devices' insides.

Ported from R3V internal/als/overview.go. to_json() gives the fields in
Go's order with its JSON names (the app reads them).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..goconv import atoi, parse_float, round_go
from .als import Clip, LiveSet, device_label
from .fingerprint import fingerprint
from .xmltree import Node


@dataclass
class Locator:
    """A locator in the arrangement.

    Attributes:
        name: Its name.
        time: Where it is, in beats.
    """
    name: str
    time: float  # beats

    def to_json(self) -> dict:
        """The locator as JSON, with Go's field names."""
        return {"name": self.name, "time": self.time}


@dataclass
class ClipSummary:
    """A clip as the overview shows it, with what its changes can be told by.

    Attributes:
        name: Its name.
        color: Live's color index (-1 for none).
        start: Where it starts in the arrangement, in beats.
        end: Where it ends, in beats.
        slot: For a session clip: the scene's index; -1 in the arrangement.
        disabled: The clip is deactivated.
    """
    name: str = ""
    color: int = -1
    start: float = 0.0  # beats (arrangement)
    end: float = 0.0
    slot: int = -1  # session: the scene's index; -1 in the arrangement
    disabled: bool = False  # deactivated clip
    # What a clip's changes can be told by (compared between versions):
    # settings Live saves, and short hashes of the parts it is made of.
    gain: float = 0.0  # dB (audio)
    warp: bool = False  # warped (audio)
    warp_mode: str = ""  # Beats, Tones, ... (audio)
    transpose: float = 0.0  # semitones (audio)
    sample: str = ""  # the sample's file name (audio)
    notes: str = ""  # MIDI notes
    loop: str = ""  # start, end and loop
    fades: str = ""
    envelopes: str = ""  # clip automation
    markers: str = ""  # warp markers

    def to_json(self) -> dict:
        """The clip as JSON, with Go's field names."""
        return {"name": self.name, "color": self.color, "start": self.start, "end": self.end, "slot": self.slot,
                "disabled": self.disabled, "gain": self.gain, "warp": self.warp, "warpMode": self.warp_mode,
                "transpose": self.transpose, "sample": self.sample, "notes": self.notes, "loop": self.loop,
                "fades": self.fades, "envelopes": self.envelopes, "markers": self.markers}


@dataclass
class TrackSummary:
    """A track as the overview shows it.

    Attributes:
        id: The track's Id.
        name: Its name.
        kind: ``midi``, ``audio``, ``group``, ``return`` or ``main``.
        group: The Id of the group it's in ("" when none).
    """
    id: str = ""
    name: str = ""
    named: bool = False  # the name was given (not one Live makes up and renumbers)
    kind: str = ""  # midi | audio | group | return | main
    color: int = -1  # Live's color index (0-69), -1 for none
    group: str = ""  # the group track's id, "" when in none
    folded: bool = False
    volume: float = 0.0  # dB; -inf is -1000
    muted: bool = False  # the track activator is off
    solo: bool = False
    devices: list[str] = field(default_factory=list)
    # The instrument a MIDI track plays (Vital, Sampler, ...); instrument_full
    # says where it is (in a rack, with its preset name).
    instrument: str = ""
    instrument_full: str = ""
    instrument_state: str = ""  # a short hash of the instrument with its settings
    clips: list[ClipSummary] = field(default_factory=list)

    def to_json(self) -> dict:
        """The track as JSON, with Go's field names."""
        return {"id": self.id, "name": self.name, "named": self.named, "kind": self.kind, "color": self.color,
                "group": self.group, "folded": self.folded, "volume": self.volume, "muted": self.muted,
                "solo": self.solo, "devices": list(self.devices), "instrument": self.instrument,
                "instrumentFull": self.instrument_full, "instrumentState": self.instrument_state,
                "clips": [c.to_json() for c in self.clips]}


@dataclass
class Overview:
    """What a set looks like at a glance.

    Attributes:
        creator: The Live that saved it.
        tempo: Its tempo.
        time_sig: The time signature, numerator and denominator.
        length: Where the last arrangement clip ends, in beats.
        scenes: The scenes' names.
        locators: The arrangement's locators.
        tracks: The tracks, in order.
        main: The main track.
    """
    creator: str = ""
    tempo: float = 0.0
    time_sig: tuple[int, int] = (4, 4)  # numerator, denominator
    length: float = 0.0  # beats: the end of the last arrangement clip
    scenes: list[str] = field(default_factory=list)
    locators: list[Locator] = field(default_factory=list)
    tracks: list[TrackSummary] = field(default_factory=list)
    main: TrackSummary = field(default_factory=TrackSummary)

    def to_json(self) -> dict:
        """The overview as JSON, with Go's field names (the app reads them)."""
        return {"creator": self.creator, "tempo": self.tempo, "timeSig": list(self.time_sig), "length": self.length,
                "scenes": list(self.scenes), "locators": [x.to_json() for x in self.locators],
                "tracks": [t.to_json() for t in self.tracks], "main": self.main.to_json()}


WARP_MODES = {"0": "Beats", "1": "Tones", "2": "Texture", "3": "Re-Pitch", "4": "Complex", "6": "Complex Pro"}

KINDS = {"MidiTrack": "midi", "AudioTrack": "audio", "GroupTrack": "group", "ReturnTrack": "return"}

# Live's instruments by element tag, as Live names them.
INSTRUMENT_NAMES = {
    "UltraAnalog": "Analog", "OriginalSimpler": "Simpler", "MultiSampler": "Sampler", "Operator": "Operator",
    "Collision": "Collision", "StringStudio": "Tension", "LoungeLizard": "Electric", "InstrumentVector": "Wavetable",
    "Drift": "Drift", "InstrumentMeld": "Meld", "InstrumentImpulse": "Impulse", "DrumGroupDevice": "Drum Rack",
    "ExternalInstrument": "External Instrument", "MxDeviceInstrument": "Max Instrument",
    "InstrumentGroupDevice": "Instrument Rack", "Bass": "Bass", "Poli": "Poli",
}


def _part(e: Node | None) -> str:
    """A short hash of one part of a clip ("" when it has none)."""
    return "" if e is None else fingerprint(e)[:10]


def _db(gain: float) -> float:
    """A gain as decibels, to one decimal (rounded as Go rounds).

    Args:
        gain: A linear gain (1 is 0 dB).

    Returns:
        The decibels; -1000 stands for minus infinity (a gain of 0).
    """
    return round_go(200 * math.log10(gain)) / 10 if gain > 0 else -1000.0


def _clip_summary(c: Clip) -> ClipSummary:
    """A clip's summary: its place and color, and short hashes of its parts.

    Args:
        c: The clip.

    Returns:
        The summary (with gain, warping, transpose and sample for an audio clip).
    """
    e = c.elem
    cs = ClipSummary(name=c.name, color=_color(e), start=c.start, end=c.end, slot=-1,
                     disabled=e.val("Disabled", "false") == "true",
                     notes=_part(e.child("Notes")), loop=_part(e.child("Loop")), fades=_part(e.child("Fades")),
                     envelopes=_part(e.child("Envelopes")), markers=_part(e.child("WarpMarkers")))
    if c.kind == "AudioClip":
        g, ok = parse_float(e.val("SampleVolume", "1"))
        if ok:
            cs.gain = _db(g)
        cs.warp = e.val("IsWarped", "false") == "true"
        cs.warp_mode = WARP_MODES.get(e.val("WarpMode", ""), "")
        coarse = parse_float(e.val("PitchCoarse", "0"))[0]
        fine = parse_float(e.val("PitchFine", "0"))[0]
        cs.transpose = coarse + fine / 100
        path = e.val("SampleRef/FileRef/RelativePath", "") or e.val("SampleRef/FileRef/Path", "")
        cs.sample = path[max(path.rfind("/"), path.rfind("\\")) + 1 :]
    return cs


def overview(s: LiveSet) -> Overview:
    """Summarizes the set."""
    ls = s.live_set()
    o = Overview(creator=s.creator())
    o.tempo = parse_float(s.tempo())[0]
    main = ls.child("MainTrack") or ls.child("MasterTrack")  # MasterTrack: before Live 12
    if main is not None:
        o.main = _summarize(main, "main", "")
        o.main.name = "Main"
        v, ok = atoi(main.val("DeviceChain/Mixer/TimeSignature/Manual", ""))
        if ok:
            o.time_sig = time_signature(v)
    o.scenes = [sc.val("Name", "") for sc in ls.find_all("Scenes/Scene")]
    o.locators = [Locator(l.val("Name", ""), parse_float(l.val("Time", "0"))[0])
                  for l in ls.find_all("Locators/Locators/Locator")]
    for t in s.tracks():
        ts = _summarize(t.elem, KINDS.get(t.kind, ""), t.id)
        ts.name = t.name
        ts.named = t.elem.val("Name/UserName", "") != ""
        if t.group_id != "-1":
            ts.group = t.group_id
        ts.devices = t.device_names()
        if t.kind == "MidiTrack":
            ts.instrument, ts.instrument_full = _instrument(t.devices())
            if ts.instrument:
                for d in t.devices():
                    if not d.tag.startswith("Midi") and d.tag != "MxDeviceMidiEffect":
                        ts.instrument_state = _part(d)
                        break
        for c in t.clips():
            cs = _clip_summary(c)
            if c.location.startswith("session["):
                cs.slot = atoi(c.location.removeprefix("session[").removesuffix("]"))[0]
            elif c.end > o.length:
                o.length = c.end
            ts.clips.append(cs)
        o.tracks.append(ts)
    return o


def _summarize(e: Node, kind: str, id: str) -> TrackSummary:
    """A track's summary: kind, color, group, mixer state, devices, instrument, clips.

    Args:
        e: The track's element.
        kind: Its kind, as the overview names it (``midi``, ``audio``, ...).
        id: Its Id.

    Returns:
        The summary.
    """
    mixer = e.find("DeviceChain/Mixer")
    t = TrackSummary(id=id, kind=kind, color=_color(e))
    t.folded = e.val("TrackUnfolded", "true") == "false" and kind == "group"
    val = (lambda p, d: mixer.val(p, d)) if mixer is not None else (lambda p, d: d)
    gain, ok = parse_float(val("Volume/Manual", "1"))
    t.volume = _db(gain if ok else 1.0)
    t.muted = val("Speaker/Manual", "true") == "false"
    t.solo = val("SoloSink", "false") == "true"
    return t


def _color(e: Node) -> int:
    """Live's color index: Color (Live 11 on) or ColorIndex."""
    for tag in ("Color", "ColorIndex"):
        c = e.child(tag)
        if c is not None:
            v, ok = atoi(c.attr("Value"))
            if ok:
                return v
    return -1


def time_signature(v: int) -> tuple[int, int]:
    """Live's time signature value: numerator-1 plus 99 times log2 of the
    denominator (201 is 4/4)."""
    if v < 0:
        return (4, 4)
    return (v % 99 + 1, 1 << (v // 99))


def _instrument(devices: list[Node]) -> tuple[str, str]:
    """The instrument in a MIDI track's devices: the first device after any
    MIDI effects; inside an Instrument Rack, the one its first chain plays."""
    for d in devices:
        if d.tag.startswith("Midi") or d.tag == "MxDeviceMidiEffect":
            continue  # a MIDI effect before the instrument
        if d.tag == "PluginDevice":
            label = device_label(d)
            return label[: label.rfind("(")].strip(), label
        if d.tag == "InstrumentGroupDevice":
            rack = "Instrument Rack"
            u = d.val("UserName", "")
            if u:
                rack += ' "' + u + '"'
            for chain in d.iter("InstrumentBranch"):
                inner = chain.find("DeviceChain/MidiToAudioDeviceChain/Devices")
                if inner is not None:
                    n, f = _instrument(inner.children)
                    if n:
                        return n, rack + ": " + f
            return "Instrument Rack", rack
        if d.tag == "MxDeviceInstrument":
            u = d.val("UserName", "")
            if u:
                return u, "Max for Live: " + u
        if d.tag in INSTRUMENT_NAMES:
            n = INSTRUMENT_NAMES[d.tag]
            u = d.val("UserName", "")
            return n, n + (' "' + u + '"' if u else "")
        return "", ""  # an audio effect first: no instrument
    return "", ""
