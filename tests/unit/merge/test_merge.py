# Ported from R3V internal/merge/golden_test.go (the merge cases) and
# merge_test.go.
import gzip

import pytest

from abletoncommit.als.als import LiveSet
from abletoncommit.als.xmltree import Node, parse
from abletoncommit.merge import merge as mg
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
    r = merge(load(d / "base.als"), load(d / "ours.als"), load(d / "theirs.als"), strategy)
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


def must_merge(base, ours, theirs, strategy, resolutions=None) -> Result:
    r = merge(base, ours, theirs, strategy, resolutions)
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
    r = must_merge(base, a, b, "fail")
    assert len(r.conflicts) == 1 and r.conflicts[0].unit == 'AudioTrack "5 Bounce + Reverb"', r.conflicts

    m = must_merge(base, a, b, "both").merged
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
    r = must_merge(base, a, b, "fail")
    assert len(r.conflicts) == 1 and r.conflicts[0].key == "track:14" and r.conflicts[0].unresolved

    # Decide that one track: take theirs (Split-B's bounce track with Amp).
    res = must_merge(base, a, b, "fail", {"track:14": "theirs"})
    assert len(res.conflicts) == 1 and not res.conflicts[0].unresolved
    names = by_name(res.merged)["5 Bounce + Reverb"].device_names()
    assert len(names) == 2 and names[0] == "Amp"

    with pytest.raises(ValueError):
        merge(base, a, b, "fail", {"track:14": "mine"})
    with pytest.raises(ValueError):
        merge(base, a, b, "mine")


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
