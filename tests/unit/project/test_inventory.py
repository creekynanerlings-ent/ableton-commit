# The project check (R3V's Inventory, internal/project/inventory.go): where
# each sample a set uses is, the Live that saved each set, and its plugins.
import gzip
import os

from abletoncommit.project import Repo
from abletoncommit.project.checkout import EXTERNAL_DIR
from abletoncommit.project.inventory import inventory

from ...conftest import write


def _ref(path="", rel="", rel_type="", pack=""):
    return (f'<SampleRef><FileRef><RelativePathType Value="{rel_type}" /><RelativePath Value="{rel}" />'
            f'<Path Value="{path}" /><LivePackName Value="{pack}" /></FileRef></SampleRef>')


def _set(*refs, creator="Ableton Live 12.4.17", plugin=""):
    devices = (f'<PluginDevice><PluginDesc><Vst3PluginInfo><Name Value="{plugin}" /></Vst3PluginInfo>'
               f'</PluginDesc></PluginDevice>') if plugin else ""
    xml = (f'<?xml version="1.0" encoding="UTF-8"?><Ableton Creator="{creator}"><LiveSet>{devices}'
           + "".join(refs) + "</LiveSet></Ableton>")
    return gzip.compress(xml.encode())


def _project(tmp_path, monkeypatch, sets: dict[str, bytes]) -> Repo:
    monkeypatch.setenv("R3V_AUTHOR", "yi")
    root = tmp_path / "Song Project"
    os.makedirs(root / "Ableton Project Info")
    for name, data in sets.items():
        write(root, name, data)
    return Repo.init(str(root))


def test_samples_sorted_by_where_they_are(tmp_path, monkeypatch):
    outside = tmp_path / "Shared" / "pad.wav"
    write(outside.parent, "pad.wav", b"x" * 1000)
    gone = tmp_path / "Old" / "snare.wav"
    root = tmp_path / "Song Project"
    r = _project(tmp_path, monkeypatch, {
        "A.als": _set(
            _ref(rel="Samples/kick.wav", rel_type="3"),  # in the project, by its relative path
            _ref(path=str(root / "Samples" / "hat.wav")),  # in the project, by its full path
            _ref(path=str(outside)),  # elsewhere on this computer
            _ref(path=str(outside)),  # (the same again: counted once)
            _ref(path=str(gone)),  # not there
            _ref(rel="Samples/lost.wav", rel_type="3"),  # in the project, but not there
            _ref(pack="Core Library", path="/Packs/Core/x.wav"),
            _ref(pack="Core Library", path="/Packs/Core/y.wav"),
            plugin="Vital"),
        "B.als": _set(_ref(path=str(outside)), creator="Ableton Live 11.3.2"),  # (and in another set)
    })
    write(root, "Samples/kick.wav", b"k")
    write(root, "Samples/hat.wav", b"h")
    inv = inventory(r)
    s = inv.samples
    assert s.in_project == 2
    assert s.external == [(str(outside), 1000)]
    assert s.missing == sorted([str(gone), "Samples/lost.wav"])
    assert s.packs == ["Core Library"] and s.pack_refs == 2
    a, b = inv.sets
    assert (a.path, a.creator, a.version, [p.name for p in a.plugins]) == ("A.als", "Ableton Live 12.4.17", "12.4.17", ["Vital"])
    assert (b.creator, b.version, b.plugins) == ("Ableton Live 11.3.2", "11.3.2", [])
    j = inv.to_json()
    assert j["samples"]["external"] == [{"path": str(outside), "size": 1000}]
    assert j["sets"][0]["plugins"] == [{"name": "Vital", "format": "VST3"}]


def test_a_sample_relinked_to_the_kept_copy_counts_as_outside(tmp_path, monkeypatch):
    # After a goto, a sample from outside the project points at the copy kept
    # with the versions (.r3v/external/<hash>/<name>): still "outside".
    root = tmp_path / "Song Project"
    kept = root / ".r3v" / EXTERNAL_DIR / ("ab" * 32) / "pad.wav"
    r = _project(tmp_path, monkeypatch, {"Song.als": _set(_ref(path=str(kept)), _ref(path=str(kept)))})
    write(kept.parent, "pad.wav", b"x" * 42)
    s = inventory(r).samples
    assert s.external == [(str(kept), 42)] and s.in_project == 0 and not s.missing


def test_files_counted_and_what_the_rules_leave_out(tmp_path, monkeypatch):
    r = _project(tmp_path, monkeypatch, {"Song.als": _set()})
    write(r.root, "Samples/kick.wav", b"12345")
    write(r.root, "Samples/kick.wav.asd", b"abc")  # Live's analysis file: left out
    inv = inventory(r)
    assert inv.ignored == 1 and inv.ignored_bytes == 3
    assert inv.files == 2 and inv.bytes == os.path.getsize(os.path.join(r.root, "Song.als")) + 5


def test_a_set_that_cant_be_read_is_reported_not_fatal(tmp_path, monkeypatch):
    r = _project(tmp_path, monkeypatch, {"Broken.als": b"not gzip", "Song.als": _set(plugin="Wider")})
    broken, song = inventory(r).sets
    assert broken.path == "Broken.als" and broken.error and broken.creator == ""
    assert song.error == "" and [p.name for p in song.plugins] == ["Wider"]
