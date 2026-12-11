# Ported from R3V internal/als (header_test, overview_test, plugins_test),
# plus fingerprint, validate and the LiveSet API.
import gzip
import json

import pytest

from abletoncommit import gojson
from abletoncommit.als import als as alsmod
from abletoncommit.als.als import LiveSet, creator_of, device_label, is_pointee_tag
from abletoncommit.als.fingerprint import fingerprint
from abletoncommit.als.overview import overview, time_signature
from abletoncommit.als.validate import repr_ints, repr_strings, validate
from abletoncommit.als.xmltree import Node, parse

from ...conftest import UPSTREAM

LIVE = UPSTREAM / "testdata" / "live"
GOLDEN = UPSTREAM / "testdata" / "golden"
MERGE1 = GOLDEN / "merge" / "1-both-add-tracks"


def need(p):
    if not p.exists():
        pytest.skip(f"{p.name} not present (upstream/r3v submodule)")
    return p


def test_creator_of(tmp_path):
    assert creator_of(str(need(LIVE / "SampleAbletonProject_v3.als"))) == "Ableton Live 12.3.1"
    assert creator_of("no-such.als") == ""
    (tmp_path / "x.als").write_bytes(b"not gzip")
    assert creator_of(str(tmp_path / "x.als")) == ""


def test_plugin_refs():
    s = LiveSet.load(str(need(LIVE / "SampleAbletonProject_v2.als")))
    ps = s.plugin_refs()
    assert len(ps) == 1
    assert (ps[0].name, ps[0].format, ps[0].uid) == ("Vital", "VST3", "56535456-6974-6176-6974-616c00000000")
    v = s.version()
    assert v and v[0].isdigit(), f"version {v!r} from {s.creator()!r}"
    assert s.plugins() == ["Vital (Vst3)"]


def test_overview():
    # R3V's test reads MergeTest-1-both-add-tracks.als; that set is the
    # golden merge case's expected result.
    s = LiveSet.from_xml(gzip.decompress(need(MERGE1 / "expected.xml.gz").read_bytes()))
    o = overview(s)
    assert (o.tempo, o.time_sig, len(o.scenes), o.length) == (111, (4, 4), 8, 64)
    assert len(o.tracks) == 8
    bass = o.tracks[0]
    assert (bass.kind, bass.name, bass.color, bass.muted) == ("midi", "1-Basic Saturated Bass", 8, True)
    assert len(bass.clips) == 1 and bass.clips[0].slot == -1 and bass.clips[0].color == 14
    assert (bass.instrument, bass.instrument_full) == ("Analog", 'Instrument Rack "Basic Saturated Bass": Analog')
    v = o.tracks[2]
    assert (v.instrument, v.instrument_full) == ("Vital", "Vital (Vst3)")
    c = o.tracks[4].clips[0]
    assert c.sample and c.warp and c.warp_mode and c.notes == ""
    c = bass.clips[0]
    assert c.notes and c.loop and c.sample == ""
    beat = o.tracks[5]
    assert (beat.kind, beat.volume, beat.muted) == ("audio", -5, False)
    assert o.tracks[6].kind == "return" and o.main.kind == "main"
    # The JSON the app reads.
    j = json.loads(gojson.marshal(o.to_json()))
    assert j["timeSig"] == [4, 4] and j["tracks"][0]["instrumentFull"].startswith("Instrument Rack")
    assert '"tempo":111,' in gojson.marshal(o.to_json())


def test_time_signature():
    for v, want in {201: (4, 4), 200: (3, 4), 302: (6, 8), 100: (2, 2), -1: (4, 4)}.items():
        assert time_signature(v) == want


def test_load_save_round_trip(tmp_path):
    for p in sorted(need(LIVE).glob("*.als")):
        s = LiveSet.load(str(p))
        raw = gzip.decompress(p.read_bytes())
        assert s.xml() == raw
        out = tmp_path / p.name
        s.save(str(out))
        assert gzip.decompress(out.read_bytes()) == raw
        assert s.gzip() == s.gzip(), "gzip must be deterministic"
        assert s.gzip()[4:8] == b"\0\0\0\0", "no mtime"
        c = s.clone()
        c.root.set("Creator", "x")
        assert s.creator() != "x"


def test_not_a_live_set(tmp_path):
    with pytest.raises(alsmod.NotALiveSet):
        LiveSet.from_xml(b"<Ableton><Other/></Ableton>")
    bad = tmp_path / "bad.als"
    bad.write_bytes(b"not gzip")
    with pytest.raises(ValueError):
        LiveSet.load(str(bad))


def test_accessors():
    s = LiveSet.load(str(need(LIVE / "SampleAbletonProject_v3.als")))
    assert s.tempo() and s.scene_count() > 0
    assert s.next_pointee_id() > 0
    s.set_next_pointee_id(12345)
    assert s.next_pointee_id() == 12345
    ids = [t.id for t in s.tracks()]
    assert len(ids) == len(set(ids)) and set(s.track_by_id()) == set(ids)
    assert all(is_pointee_tag(e.tag) for e in s.pointee_elements())
    for t in s.tracks():
        assert t.kind in alsmod.TRACK_TAGS and t.group_id
        for c in t.clips():
            assert c.location == "arrangement" or c.location.startswith("session[")
    refs = s.sample_refs()
    assert refs and all(r.relative_path or r.path for r in refs)


def test_is_pointee_tag():
    assert is_pointee_tag("AutomationTarget") and is_pointee_tag("Pointee")
    assert is_pointee_tag("ControllerTargets.0") and not is_pointee_tag("Track")


def test_device_label():
    assert device_label(parse(b'<Reverb><UserName Value="Hall" /></Reverb>')) == 'Reverb "Hall"'
    assert device_label(parse(b"<Reverb />")) == "Reverb"
    vst = parse(b'<PluginDevice><PluginDesc><VstPluginInfo><PlugName Value="Serum" /></VstPluginInfo></PluginDesc></PluginDevice>')
    assert device_label(vst) == "Serum (Vst)"
    assert device_label(parse(b"<PluginDevice />")) == "? (Plugin)"


def test_vst2_plugin_ref():
    xml = (b'<Ableton><LiveSet><PluginDevice><PluginDesc><VstPluginInfo><PlugName Value="Serum" />'
           b'<UniqueId Value="1483109208" /><Path Value="C:\\VST\\Serum_x64.dll" /></VstPluginInfo>'
           b'</PluginDesc></PluginDevice></LiveSet></Ableton>')
    (p,) = LiveSet.from_xml(xml).plugin_refs()
    assert (p.name, p.format, p.uid, p.file) == ("Serum", "VST", "1483109208", "Serum_x64.dll")


def test_fingerprint_ignores_noise():
    a = parse(b'<T Id="1"><Name Value="x" /><LomId Value="5" /><FileRef><Path Value="/a" />'
              b'<OriginalCrc Value="7" /></FileRef><D Id="9" SelectedToolPanel="3" /></T>')
    b = parse(b'<T Id="1"><Name Value="x" /><LomId Value="6" /><FileRef><Path Value="/b" />'
              b'<OriginalCrc Value="7" /></FileRef><D Id="10" SelectedToolPanel="4" /></T>')
    assert fingerprint(a) == fingerprint(b)
    c = parse(b'<T Id="1"><Name Value="y" /></T>')
    assert fingerprint(a) != fingerprint(c)
    assert fingerprint(None) == "<none>"
    assert fingerprint(a, "Name") != fingerprint(a)
    # Track ids are identity: they count.
    assert fingerprint(parse(b'<MidiTrack Id="1" />')) != fingerprint(parse(b'<MidiTrack Id="2" />'))


def test_fingerprint_is_gos(formats):
    """Go's own fingerprints of tricky snippets: noise, sorted attributes,
    kept track ids, trimmed (Unicode) space, FileRef locations, skips."""
    for c in formats["fingerprints"]:
        assert fingerprint(parse(c["xml"].encode()), *c["skip"]) == c["hash"], c["xml"]


def test_validate_golden():
    cases = json.loads(need(GOLDEN / "validate.json").read_text())
    assert cases
    for c in cases:
        got = validate(LiveSet.load(str(UPSTREAM / c["file"])))
        assert got == c["issues"], c["file"]


def test_validate_finds_problems():
    s = LiveSet.load(str(need(LIVE / "SampleAbletonProject_v3.als")))
    assert validate(s) == []
    tracks = s.tracks()
    t0 = tracks[0]
    t0.elem.set("Id", tracks[1].id)
    s.set_next_pointee_id(0)
    issues = validate(s)
    assert any(i.startswith("duplicate track ids:") for i in issues)
    assert any(i.startswith("NextPointeeId 0 <=") for i in issues)


def test_reprs():
    assert repr_strings(["a", "b"]) == "['a', 'b']" and repr_strings([]) == "[]"
    assert repr_ints([1, 2]) == "[1, 2]"
