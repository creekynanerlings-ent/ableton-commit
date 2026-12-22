# Ported from R3V internal/merge/golden_test.go (the merge cases) and
# merge_test.go.
import gzip

import pytest

from abletoncommit.als.als import LiveSet
from abletoncommit.als.fingerprint import fingerprint
from abletoncommit.als.xmltree import Node, parse
from abletoncommit.merge.merge import Result, merge, retail, three_way

from ...conftest import UPSTREAM

GOLDEN = UPSTREAM / "testdata" / "golden" / "merge"


def _cases():
    if not GOLDEN.exists():
        return []
    return sorted(p.name for p in GOLDEN.iterdir() if p.is_dir())


def load(p) -> LiveSet:
    return LiveSet.load(str(p))


def _first_diff(a: bytes, b: bytes) -> str:
    i = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), min(len(a), len(b)))
    lo = max(0, i - 200)
    return f"at byte {i}\nwant: {a[lo:i+100]!r}\n got: {b[lo:i+100]!r}"


@pytest.mark.parametrize("name", _cases())
def test_golden_merge(name):
    d = GOLDEN / name
    strategy = (d / "strategy.txt").read_text()
    r = merge(load(d / "base.als"), load(d / "ours.als"), load(d / "theirs.als"), strategy, deep=False)  # R3V's, byte for byte
    want_report = (d / "report.txt").read_text().replace("\r\n", "\n")
    assert r.report() == want_report
    want = gzip.decompress((d / "expected.xml.gz").read_bytes())
    got = r.merged.xml()
    assert got == want, _first_diff(want, got)


def test_golden_cases_present():
    if not _cases():
        pytest.skip("upstream/r3v submodule not checked out")
    assert len(_cases()) >= 20


# --- ported from merge_test.go: native tests on real fixtures ---

PROJECT = UPSTREAM / "testdata" / "live"


def fixture(name: str) -> LiveSet:
    return load(PROJECT / name)


def by_name(s: LiveSet) -> dict:
    return {t.name: t for t in s.tracks()}


def must_merge(base, ours, theirs, strategy, resolutions=None, deep=True) -> Result:
    r = merge(base, ours, theirs, strategy, resolutions, deep=deep)
    assert not r.issues, f"validation issues:\n{r.report()}"
    LiveSet.from_xml(r.merged.xml())  # survives a serialize/parse cycle
    return r


def test_fixtures_are_valid():
    from abletoncommit.als.validate import validate

    for f in sorted(PROJECT.glob("*.als")) + sorted((PROJECT / "Backup").glob("*.als")):
        if f.name.startswith("MergeTest-"):
            continue
        assert validate(load(f)) == [], f.name


def test_identical_sides_is_noop():
    from abletoncommit.diff.diff import diff

    base = fixture("SampleAbletonProject_v2.als")
    r = must_merge(base, base.clone(), base.clone(), "fail")
    assert not r.conflicts and diff(base, r.merged).empty(), r.report()
    assert r.report() == "  (nothing to merge)"


def test_save_only_noise_has_no_diff():
    from abletoncommit.diff.diff import diff

    a = fixture("Backup/SampleAbletonProject [2026-09-28 200235].als")
    b = fixture("Backup/SampleAbletonProject [2026-09-28 200308].als")
    d = diff(a, b)
    assert d.empty(), d.render()


def test_real_split():
    """Split-A and Split-B were both edited by hand in Live from the same v2."""
    from abletoncommit.diff.diff import envelopes

    base = fixture("SampleAbletonProject_v2.als")
    a, b = fixture("Split-A.als"), fixture("Split-B.als")
    r = must_merge(base, a, b, "fail", deep=False)
    assert len(r.conflicts) == 1 and r.conflicts[0].unit == 'AudioTrack "5 Bounce + Reverb"', r.conflicts

    m = must_merge(base, a, b, "both", deep=False).merged
    tracks = by_name(m)
    audios, drum = tracks["Audios"], tracks["Drum"]
    assert audios.kind == "GroupTrack" and drum.id != audios.id
    beat = tracks["4-80s Beat 90 bpm"]
    assert beat.group_id == audios.id
    assert beat.elem.val("DeviceChain/Mixer/Speaker/Manual", "") == "false", "theirs muted it"
    assert tracks["# Bounce + Reverb [theirs]"].group_id == audios.id, "conflict copy not in ours' group"
    assert sorted(envelopes(tracks["6 Bounce + Reverb"].elem)) == ["Mixer: Volume", "Reverb: MixDirect"]


def test_per_conflict_resolution():
    base = fixture("SampleAbletonProject_v2.als")
    a, b = fixture("Split-A.als"), fixture("Split-B.als")
    r = must_merge(base, a, b, "fail", deep=False)
    assert len(r.conflicts) == 1 and r.conflicts[0].key == "track:14" and r.conflicts[0].unresolved

    # Decide that one track: take theirs (Split-B's bounce track with Amp).
    res = must_merge(base, a, b, "fail", {"track:14": "theirs"}, deep=False)
    assert len(res.conflicts) == 1 and not res.conflicts[0].unresolved
    names = by_name(res.merged)["5 Bounce + Reverb"].device_names()
    assert len(names) == 2 and names[0] == "Amp"

    with pytest.raises(ValueError):
        merge(base, a, b, "fail", {"track:14": "mine"})
    with pytest.raises(ValueError):
        merge(base, a, b, "mine")


# --- value by value (deep.py): both sides changed one track ---


def test_real_split_automation_of_one_control_conflicts():
    """Split-A and Split-B both drew Volume automation on the bounce track,
    differently: one control's automation is one value, so a conflict (not
    two lanes for one control)."""
    base = fixture("SampleAbletonProject_v2.als")
    r = must_merge(base, fixture("Split-A.als"), fixture("Split-B.als"), "fail")
    (c,) = r.conflicts
    assert c.key.startswith("track:14/") and c.key.endswith(">16136"), c.key
    assert c.setting == "automation" and c.description == "both changed automation", c.description
    assert (c.ours_value, c.theirs_value) == ("added automation", "added automation")
    # Either side's lane for that control can be picked; Split-A's change to
    # the other lane (which Split-B left alone) is kept either way.
    def points(ls):  # (target ids may be renumbered by the merge: compare the points)
        lanes = ls.track_by_id()["14"].elem.find("AutomationEnvelopes/Envelopes").children
        return [fingerprint(e.find("Automation/Events")) for e in lanes]

    a = points(fixture("Split-A.als"))
    for side, want in (("ours", "Split-A.als"), ("theirs", "Split-B.als")):
        got = must_merge(base, fixture("Split-A.als"), fixture("Split-B.als"), "fail", {c.key: side}).merged
        assert points(got) == [a[0], points(fixture(want))[1]]


def test_one_side_automation_merges_with_other_values():
    """Split-B's track (an Amp, muted, Volume automation) against ours only
    changing the Reverb: all of it kept."""
    from abletoncommit.diff.diff import envelopes

    base = fixture("SampleAbletonProject_v2.als")
    ours = _v2_edit((V2_BOUNCE, REVERB + "DecayTime/Manual", "4000"))
    r = must_merge(base, ours, fixture("Split-B.als"), "fail")
    assert 'AudioTrack "5 Bounce + Reverb": merged (changes on both sides)' in r.log, r.report()
    t = r.merged.track_by_id()[V2_BOUNCE]
    assert t.device_names() == ["Amp", "Reverb"], "theirs' Amp"
    assert t.elem.val("DeviceChain/Mixer/Speaker/Manual", "") == "false", "theirs muted it"
    assert t.elem.val(REVERB + "DecayTime/Manual", "") == "4000", "ours' reverb"
    assert sorted(envelopes(t.elem)) == ["Mixer: Volume", "Reverb: MixDirect"]


V2_BOUNCE, V2_VITAL = "14", "13"  # Reverb on the bounce track; Vital (VST3) on its own


def _v2_edit(*edits):
    ls = fixture("SampleAbletonProject_v2.als")
    for tid, path, v in edits:
        t = ls.track_by_id()[tid].elem
        n = t.find(path)
        assert n is not None, path
        if v.startswith("text:"):
            n.text = n.text.replace(n.text.strip()[:12], v[5:], 1)
        else:
            n.set("Value", v)
    return ls


VOLUME = "DeviceChain/Mixer/Volume/Manual"
PAN = "DeviceChain/Mixer/Pan/Manual"
REVERB = "DeviceChain/DeviceChain/Devices/Reverb/"
VITAL = "DeviceChain/DeviceChain/Devices/PluginDevice/"
VITAL_STATE = VITAL + "PluginDesc/Vst3PluginInfo/Preset/Vst3Preset/ProcessorState"


@pytest.mark.parametrize("ours,theirs", [
    # a track's own values
    ((V2_BOUNCE, VOLUME, "0.25"), (V2_BOUNCE, PAN, "-0.5")),
    # an Ableton effect: two settings of one device, and a setting vs the track
    ((V2_BOUNCE, REVERB + "DecayTime/Manual", "4000"), (V2_BOUNCE, REVERB + "PreDelay/Manual", "20")),
    ((V2_BOUNCE, REVERB + "DecayTime/Manual", "4000"), (V2_BOUNCE, VOLUME, "0.25")),
    ((V2_BOUNCE, REVERB + "On/Manual", "false"), (V2_BOUNCE, PAN, "0.3")),
    # a plug-in: its state (a knob turned in its window) vs the track
    ((V2_VITAL, VITAL_STATE, "text:AAAAAAAAAAAA"), (V2_VITAL, VOLUME, "0.25")),
    ((V2_VITAL, VITAL_STATE, "text:AAAAAAAAAAAA"), (V2_VITAL, PAN, "-1")),
    # the same change on both sides
    ((V2_VITAL, VITAL_STATE, "text:AAAAAAAAAAAA"), (V2_VITAL, VITAL_STATE, "text:AAAAAAAAAAAA")),
], ids=["volume+pan", "reverb two settings", "reverb+volume", "reverb off+pan", "plugin+volume",
        "plugin+pan", "plugin same change"])
def test_value_changes_on_one_track_merge(ours, theirs):
    base = fixture("SampleAbletonProject_v2.als")
    r = must_merge(base, _v2_edit(ours), _v2_edit(theirs), "fail")
    assert r.conflicts == [], r.report()
    want = _v2_edit(ours, theirs)
    for tid in {ours[0], theirs[0]}:
        assert fingerprint(r.merged.track_by_id()[tid].elem, "Sends") == \
            fingerprint(want.track_by_id()[tid].elem, "Sends")


@pytest.mark.parametrize("ours,theirs,where", [
    ((V2_BOUNCE, VOLUME, "0.25"), (V2_BOUNCE, VOLUME, "0.7"), "Volume"),
    ((V2_BOUNCE, REVERB + "DecayTime/Manual", "4000"), (V2_BOUNCE, REVERB + "DecayTime/Manual", "900"), "DecayTime"),
    ((V2_VITAL, VITAL_STATE, "text:AAAAAAAAAAAA"), (V2_VITAL, VITAL_STATE, "text:BBBBBBBBBBBB"), 'plug-in "Vital" › settings'),
], ids=["volume", "reverb decay", "plugin state"])
def test_same_value_changed_differently_conflicts(ours, theirs, where):
    base = fixture("SampleAbletonProject_v2.als")
    o, t = _v2_edit(ours), _v2_edit(theirs)
    r = must_merge(base, o, t, "fail")
    (c,) = r.conflicts
    assert c.key.startswith(f"track:{ours[0]}/") and c.unresolved and where in c.setting, (c.key, c.setting)
    assert c.description == "both changed " + c.setting
    # Decided for that setting alone.
    for side, want in (("theirs", t), ("ours", o)):
        got = must_merge(base, o, t, "fail", {c.key: side}).merged
        assert fingerprint(got.track_by_id()[ours[0]].elem) == fingerprint(want.track_by_id()[ours[0]].elem)
    # Still decided for the whole track too (R3V's key).
    got = must_merge(base, o, t, "fail", {"track:" + ours[0]: "theirs"}).merged
    assert fingerprint(got.track_by_id()[ours[0]].elem) == fingerprint(t.track_by_id()[ours[0]].elem)


def _track_fp(ls, tid):
    return fingerprint(ls.track_by_id()[tid].elem, "Sends")


def test_each_clashing_setting_is_its_own_choice():
    """Two settings both changed differently plus one change on each side
    alone: two choices, with values for people; picking one each way keeps
    both picks and everything else."""
    base = fixture("SampleAbletonProject_v2.als")
    decay = REVERB + "DecayTime/Manual"
    o = _v2_edit((V2_BOUNCE, VOLUME, "0.25"), (V2_BOUNCE, decay, "4000"), (V2_BOUNCE, PAN, "-0.5"))
    t = _v2_edit((V2_BOUNCE, VOLUME, "0.7"), (V2_BOUNCE, decay, "900"), (V2_BOUNCE, REVERB + "On/Manual", "false"))
    r = must_merge(base, o, t, "fail")
    got = {c.setting: c for c in r.conflicts}
    assert set(got) == {"Mixer › Volume", "Reverb › DecayTime"}, list(got)
    vol = got["Mixer › Volume"]
    assert (vol.ours_value, vol.theirs_value) == ("-12.0 dB", "-3.1 dB")
    assert (got["Reverb › DecayTime"].ours_value, got["Reverb › DecayTime"].theirs_value) == ("4000", "900")
    assert all(c.unit == r.conflicts[0].unit and c.unresolved for c in r.conflicts)

    m = must_merge(base, o, t, "fail", {vol.key: "theirs", got["Reverb › DecayTime"].key: "ours"})
    assert not [c for c in m.conflicts if c.unresolved]
    want = _v2_edit((V2_BOUNCE, VOLUME, "0.7"), (V2_BOUNCE, decay, "4000"), (V2_BOUNCE, PAN, "-0.5"),
                    (V2_BOUNCE, REVERB + "On/Manual", "false"))
    assert _track_fp(m.merged, V2_BOUNCE) == _track_fp(want, V2_BOUNCE)
    assert not m.issues


@pytest.mark.parametrize("strategy,vol", [("ours", "0.25"), ("theirs", "0.7")])
def test_strategy_decides_every_setting(strategy, vol):
    base = fixture("SampleAbletonProject_v2.als")
    o = _v2_edit((V2_BOUNCE, VOLUME, "0.25"), (V2_BOUNCE, PAN, "-0.5"))
    t = _v2_edit((V2_BOUNCE, VOLUME, "0.7"), (V2_BOUNCE, REVERB + "On/Manual", "false"))
    m = must_merge(base, o, t, strategy)
    (c,) = m.conflicts
    assert not c.unresolved and c.resolution == ("kept ours" if strategy == "ours" else "took theirs")
    want = _v2_edit((V2_BOUNCE, VOLUME, vol), (V2_BOUNCE, PAN, "-0.5"), (V2_BOUNCE, REVERB + "On/Manual", "false"))
    assert _track_fp(m.merged, V2_BOUNCE) == _track_fp(want, V2_BOUNCE)


def test_pan_and_switches_shown_for_people():
    base = fixture("SampleAbletonProject_v2.als")
    o = _v2_edit((V2_BOUNCE, PAN, "-0.5"), (V2_BOUNCE, REVERB + "On/Manual", "false"))
    t = _v2_edit((V2_BOUNCE, PAN, "1"), (V2_BOUNCE, REVERB + "On/Manual", "true"))
    if fixture("SampleAbletonProject_v2.als").track_by_id()[V2_BOUNCE].elem.find(REVERB + "On/Manual").get("Value") == "true":
        t = _v2_edit((V2_BOUNCE, PAN, "1"))  # (on already: only pan can clash)
    got = {c.setting: (c.ours_value, c.theirs_value) for c in must_merge(base, o, t, "fail").conflicts}
    assert got["Mixer › Pan"] == ("25L", "50R")


def test_both_strategy_keeps_two_tracks():
    """"Keep both" is decided per track, and copies it as R3V does."""
    base = fixture("SampleAbletonProject_v2.als")
    o, t = _v2_edit((V2_BOUNCE, VOLUME, "0.25")), _v2_edit((V2_BOUNCE, VOLUME, "0.7"))
    m = must_merge(base, o, t, "both")
    assert any("[theirs]" in tr.name for tr in m.merged.tracks()), [tr.name for tr in m.merged.tracks()]


def test_deep_keeps_formatting():
    """A merged track is written as Live writes it (indentation and all)."""
    base = fixture("SampleAbletonProject_v2.als")
    r = must_merge(base, _v2_edit((V2_BOUNCE, VOLUME, "0.25")), _v2_edit((V2_BOUNCE, PAN, "-0.5")), "fail")
    want = _v2_edit((V2_BOUNCE, VOLUME, "0.25"), (V2_BOUNCE, PAN, "-0.5"))
    assert r.merged.xml() == want.xml()


# --- helpers ---


def test_three_way():
    assert three_way("b", "b", "b") == "ours"
    assert three_way("b", "o", "b") == "ours"
    assert three_way("b", "b", "t") == "theirs"
    assert three_way("b", "x", "x") == "ours"
    assert three_way("b", "o", "t") == "conflict"


def test_retail():
    p = parse(b"<P>\n\t\t<A />\n\t</P>")
    p.append(Node("B"))
    retail(p)
    assert [c.tail for c in p.children] == ["\n\t\t", "\n\t"]
    p.children = []
    retail(p)
    assert p.text == ""
    q = Node("Q", children=[Node("X")])
    retail(q)
    assert q.children[0].tail == "\n"


def test_number_written_differently_is_no_change():
    """Live re-saves 0.5011872 as 0.501187205: not a change that clashes
    with theirs (found in Live: a merge refused over it)."""
    base = _v2_edit((V2_BOUNCE, VOLUME, "0.5011872"))
    ours = _v2_edit((V2_BOUNCE, VOLUME, "0.501187205"), (V2_BOUNCE, PAN, "-0.5"))
    theirs = _v2_edit((V2_BOUNCE, VOLUME, "0.1"))
    r = must_merge(base, ours, theirs, "fail")
    assert r.conflicts == [], r.report()
    got = r.merged.track_by_id()[V2_BOUNCE].elem
    assert (got.find(VOLUME).attr("Value"), got.find(PAN).attr("Value")) == ("0.1", "-0.5")


@pytest.mark.parametrize("missing_in", ["ours", "theirs"])
def test_taking_a_section_one_side_lacks_keeps_it_as_it_was(missing_in):
    """Theirs' locators are taken, but one side's set has no <Locators> (a set
    from another Live): that part stays as it was, and the log says so, where
    R3V would stop."""
    base = fixture("SampleAbletonProject_v2.als")
    ours, theirs = base.clone(), base.clone()
    side = ours if missing_in == "ours" else theirs
    if missing_in == "ours":
        base = base.clone()
        base.live_set().remove(base.live_set().need("Locators"))  # (so only theirs changed it)
    side.live_set().remove(side.live_set().need("Locators"))
    r = merge(base, ours, theirs, "theirs", None)
    who = "yours" if missing_in == "ours" else "theirs"
    assert f"locators: {who} has no Locators, kept as it was" in r.log, r.report()
    assert (r.merged.live_set().find("Locators") is None) == (missing_in == "ours")


def test_need_names_what_a_damaged_set_lacks():
    s = fixture("SampleAbletonProject_v2.als")
    s.live_set().remove(s.live_set().need("Tracks"))
    with pytest.raises(ValueError, match="<LiveSet> has no Tracks"):
        s.tracks()
