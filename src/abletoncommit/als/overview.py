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
    name: str
    time: float  # beats

    def to_json(self) -> dict:
        return {"name": self.name, "time": self.time}


@dataclass
class ClipSummary:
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
        return {"name": self.name, "color": self.color, "start": self.start, "end": self.end, "slot": self.slot,
                "disabled": self.disabled, "gain": self.gain, "warp": self.warp, "warpMode": self.warp_mode,
                "transpose": self.transpose, "sample": self.sample, "notes": self.notes, "loop": self.loop,
                "fades": self.fades, "envelopes": self.envelopes, "markers": self.markers}


@dataclass
class TrackSummary:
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
        return {"id": self.id, "name": self.name, "named": self.named, "kind": self.kind, "color": self.color,
                "group": self.group, "folded": self.folded, "volume": self.volume, "muted": self.muted,
                "solo": self.solo, "devices": list(self.devices), "instrument": self.instrument,
                "instrumentFull": self.instrument_full, "instrumentState": self.instrument_state,
                "clips": [c.to_json() for c in self.clips]}


@dataclass
class Overview:
    creator: str = ""
    tempo: float = 0.0
    time_sig: tuple[int, int] = (4, 4)  # numerator, denominator
    length: float = 0.0  # beats: the end of the last arrangement clip
    scenes: list[str] = field(default_factory=list)
    locators: list[Locator] = field(default_factory=list)
    tracks: list[TrackSummary] = field(default_factory=list)
    main: TrackSummary = field(default_factory=TrackSummary)

    def to_json(self) -> dict:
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
    return round_go(200 * math.log10(gain)) / 10 if gain > 0 else -1000.0


def _clip_summary(c: Clip) -> ClipSummary:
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
