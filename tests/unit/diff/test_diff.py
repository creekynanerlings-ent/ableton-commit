# Ported from R3V internal/diff/weight_test.go and the golden diff in
# internal/merge/golden_test.go, plus unit tests of the diff parts.
import json

import pytest

from abletoncommit.als.als import LiveSet
from abletoncommit.als.xmltree import parse
from abletoncommit.diff import weight as w
from abletoncommit.diff.diff import SetDiff, TrackChange, diff, envelopes, leaves, opcodes, param_labels

from ...conftest import UPSTREAM

GOLDEN = UPSTREAM / "testdata" / "golden"
LIVE = UPSTREAM / "testdata" / "live"

_cache: dict = {}


def load(rel: str) -> LiveSet:
    if rel not in _cache:
        _cache[rel] = LiveSet.load(str(UPSTREAM / rel))
    return _cache[rel]


def _cases():
    p = GOLDEN / "diff.json"
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8"))


def test_golden_diff():
    """Every case of R3V's golden diff renders exactly."""
    cases = _cases()
    if not cases:
        pytest.skip("upstream/r3v submodule not checked out")
    failed = []
    for c in cases:
        got = diff(load(c["a"]), load(c["b"])).render()
        if got != c["expected"]:
            failed.append((c, got))
    if failed:
        c, got = failed[0]
        pytest.fail(f"{len(failed)}/{len(cases)} differ; first: {c['a']} -> {c['b']}\n"
                    f"--- want\n{c['expected']}\n--- got\n{got}")


def test_no_changes():
    s = LiveSet.load(str(LIVE / "SampleAbletonProject.als"))
    d = diff(s, s.clone())
    assert d.empty() and d.render() == "(no changes)" and d.weight() == ""


def test_render():
    d = SetDiff(["tempo: 120 -> 124"], [TrackChange("3", "Bass", "MidiTrack", "added", ["devices: (none)"])], True)
    assert d.render() == ('~ tempo: 120 -> 124\n~ track order changed\n+ MidiTrack "Bass" (id 3)\n'
                          "    devices: (none)")


def test_leaves():
    e = parse(b'<D><P Id="1" Value="a"><Manual Value="1" /></P><P Value="b" /><LomId Value="3" /><T>  x  </T></D>')
    assert leaves(e) == {"/P@Value": "a", "/P/Manual@Value": "1", "/P[1]@Value": "b", "/T#text": "x"}


def test_opcodes_match_difflib():
    assert opcodes(["a", "b", "c"], ["a", "x", "c", "d"]) == [
        ("equal", 0, 1, 0, 1), ("replace", 1, 2, 1, 2), ("equal", 2, 3, 2, 3), ("insert", 3, 3, 3, 4)]
    # No autojunk: R3V's port has none, even for long lists.
    long = ["x"] * 300
    assert opcodes(long, long) == [("equal", 0, 300, 0, 300)]


def test_param_labels_and_envelopes():
    unit = parse(
        b'<AudioTrack Id="1"><DeviceChain><Mixer><Volume><AutomationTarget Id="10" /></Volume></Mixer>'
        b'<Sends><TrackSendHolder Id="1"><Send><AutomationTarget Id="11" /></Send></TrackSendHolder></Sends>'
        b'<Devices><Reverb><MixDirect><AutomationTarget Id="12" /></MixDirect></Reverb></Devices></DeviceChain>'
        b'<AutomationEnvelopes><Envelopes><AutomationEnvelope><EnvelopeTarget><PointeeId Value="12" />'
        b'</EnvelopeTarget><Automation><Events /></Automation></AutomationEnvelope><AutomationEnvelope>'
        b'<EnvelopeTarget><PointeeId Value="99" /></EnvelopeTarget></AutomationEnvelope></Envelopes>'
        b"</AutomationEnvelopes></AudioTrack>")
    labels = param_labels(unit)
    assert labels == {"10": "Mixer: Volume", "11": "Send B: Send", "12": "Reverb: MixDirect"}
    assert set(envelopes(unit)) == {"Reverb: MixDirect", "target 99"}
    assert envelopes(None) == {}


def test_detail_weight():
    for d, want in {
        'renamed: "Bass" -> "Sub Bass"': w.TIDY,
        "group: -1 -> 15": w.TIDY,
        "~ other changes": w.TIDY,
        "+ device Reverb": w.SOUND,
        "~ device Vital (Vst3): exposed params Cutoff": w.SOUND,
        "~ device Vital (Vst3): settings changed": w.SOUND,
        "~ device Vital (Vst3): plugin state changed (opaque)": w.NOISE,
        '+ clip "Fill" session[2] 0-8': w.ARRANGEMENT,
        '~ clip "Fill" arrangement: notes changed': w.ARRANGEMENT,
        '~ clip "Fill" arrangement: name, color changed': w.TIDY,
        '~ clip "Fill" arrangement: color changed': w.TIDY,
        "mixer volume: 0.0 dB -> -3.0 dB": w.MIX,
        "sends: ['1'] -> ['0.5']": w.MIX,
        "routing audio out: AudioOut/Main -> AudioOut/GroupTrack": w.MIX,
        "+ automation Mixer: Volume": w.MIX,
        "~ automation Reverb: MixDirect": w.MIX,
        "devices: Reverb": w.ARRANGEMENT,
        "something new": w.TIDY,
    }.items():
        assert w.detail_weight(d) == want, d


def test_set_weight():
    plugin = TrackChange("1", "", "", "modified", ["~ device Vital (Vst3): plugin state changed (opaque)"])
    assert plugin.weight() == w.NOISE, "plugin state alone is noise"
    d = SetDiff(order_changed=True, track_changes=[plugin])
    assert d.weight() == w.TIDY
    d.global_changes = ["tempo: 120 -> 124"]
    assert d.weight() == w.ARRANGEMENT
    assert TrackChange("1", "", "", "added").weight() == w.ARRANGEMENT
    assert SetDiff().weight() == ""
    assert TrackChange("1", "", "", "modified", []).weight() == w.TIDY


def test_global_weight():
    assert w.global_weight("scenes changed") == w.ARRANGEMENT
    assert w.global_weight("grooves changed") == w.SOUND
    assert w.global_weight("main track + automation Mixer: Tempo") == w.MIX
    assert w.global_weight("sends_pre changed") == w.MIX
    assert w.global_weight("locators changed") == w.TIDY
