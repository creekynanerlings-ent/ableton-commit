# Ported from R3V internal/profile/profile_test.go (the parts this port has),
# plus Go's path.Match rules.
import os

import pytest

from abletoncommit.project import rules
from abletoncommit.project.rules import Profile, ProfileError, core, go_match, match_path

from ...conftest import write


@pytest.mark.parametrize("pattern,rel,is_dir,want", [
    ("*.asd", "Samples/kick.wav.asd", False, True),
    ("*.asd", "kick.wav", False, False),
    ("/Backup/", "Backup", True, True),
    ("/Backup/", "Backup/Song [1].als", False, True),
    ("/Backup/", "Sub/Backup/x.als", False, False),  # anchored: the project's own only
    ("Backup/", "Sub/Backup/x.als", False, True),  # not anchored: any folder of that name
    ("Exports/", "Exports", False, False),  # folders only
    ("**/Exports/", "a/b/Exports/mix.wav", False, True),
    ("Samples/*.wav", "Samples/kick.wav", False, True),
    ("Samples/*.wav", "Samples/Drums/kick.wav", False, False),
    ("SAMPLES/*.WAV", "samples/Kick.wav", False, True),  # case ignored
])
def test_match_path(pattern, rel, is_dir, want):
    assert match_path(pattern, rel, is_dir) == want


@pytest.mark.parametrize("pattern,name,want", [
    ("*", "abc", True), ("*", "a/b", False), ("a?c", "abc", True), ("a?c", "a/c", False),
    ("[abc]", "b", True), ("[^abc]", "d", True), ("[^abc]", "a", False), ("[a-c]x", "bx", True),
    ("\\*", "*", True), ("\\*", "a", False), ("[\\]]", "]", True), ("*.WAV", "x.WAV", True),
])
def test_go_match(pattern, name, want):
    assert go_match(pattern, name) == want


@pytest.mark.parametrize("bad", ["[", "[]", "[a-", "\\", "[z-a]", "[-a]"])
def test_go_match_bad_pattern(bad):
    with pytest.raises(ValueError):
        go_match(bad, "x")
    with pytest.raises(ProfileError):
        rules.check_pattern(bad)


def test_core():
    assert core(".r3v/HEAD", False) and core(".git", True) and core("a/.git/x", False)
    assert core(".DS_Store", False) and core("Thumbs.db", False) and core(".r3v-123", False)
    assert core("Icon\r", False) and core("Samples/Icon\r", False)  # macOS custom folder icon
    assert not core("Icon", False) and not core("Icon.png", False)
    assert core("x~lock~", False) and not core("Song.als", False) and not core(".gitignore", False)


def test_detect_ableton(tmp_path):
    write(tmp_path, "Song.als", "x")
    p = Profile.detect(str(tmp_path))
    assert [a.preset for a in p.applied()] == ["ableton"]
    assert p.ignored("Backup/Song [1].als", False) and p.ignored("Samples/kick.wav.asd", False)
    assert not p.ignored("Song.als", False) and not p.ignored("Samples/kick.wav", False)
    assert p.explain("Backup", True).by == 'preset ableton: ignore "/Backup/"'
    assert p.running() == ["ableton-live"] and p.tool() == "Ableton Live"
    assert p.kind("Song.als") == "set" and p.kind("Samples/k.WAV") == "audio" and p.kind("x.txt") == "other"
    assert p.handler("Song.als").merge == "ableton-set" and p.handler("a.txt").merge == ""
    assert rules.looks_like_project(str(tmp_path))
    empty = tmp_path / "empty"
    empty.mkdir()
    assert not rules.looks_like_project(str(empty))


def test_detect_inside(tmp_path):
    """A Live project inside the project folder gets its own rules there."""
    write(tmp_path, "readme.txt", "x")
    write(tmp_path, "Songs/Song Project/Song.als", "x")
    p = Profile.detect(str(tmp_path))
    assert [(a.folder, a.preset) for a in p.applied()] == [("Songs/Song Project", "ableton")]
    assert p.ignored("Songs/Song Project/Backup/x.als", False)
    assert not p.ignored("Backup/x.als", False)


def test_parse_rules(tmp_path):
    write(tmp_path, "Song.als", "x")
    data = b'requires: "0.1.0"\npresets:\n  ./: ableton\nrules:\n  - ignore: "**/Exports/"\n  - track: "*.asd"\n'
    p = Profile.parse(data, str(tmp_path))
    assert p.from_file and p.ignored("Exports/mix.wav", False) and not p.ignored("kick.asd", False)
    assert p.explain("kick.asd", False).by == 'rule 2: track "*.asd"'
    assert p.explain(".r3v.yaml", False).by == ".r3v.yaml is always tracked"
    assert not p.skip_dir("Backup")  # a track rule: folders are looked in
    assert p.needs_newer("0.0.9") == "0.1.0" and p.needs_newer("0.1.0") == ""


def test_parses_what_r3v_writes(tmp_path):
    """The .r3v.yaml R3V writes when it finds the presets (comments and all)."""
    data = (b"# R3V's rules for this project\nrequires: \"0.1.0\"\npresets:\n  ./: ableton  # found by R3V\n"
            b"rules:\n  # - ignore: \"Exports/\"\n")
    p = Profile.parse(data, str(tmp_path))
    assert [(a.folder, a.preset, a.detected) for a in p.applied()] == [("", "ableton", False)]


@pytest.mark.parametrize("bad,why", [
    (b"rules:\n  - ignore: a\n    track: b\n", "one per rule"),
    (b"rules:\n  - ignore: '['\n", "bad pattern"),
    (b"presets:\n  ./: unity\n", "knows only ableton"),
    (b"presets:\n  ./: nope\n", "not a preset"),
    (b"ignor: x\n", "unknown field"),
    (b"requires: banana\n", "not a version"),
    (b": : :\n", "."),
    (b"gitignore: true\n", "not supported"),
])
def test_bad_files(tmp_path, bad, why):
    with pytest.raises(ProfileError, match=why):
        Profile.parse(bad, str(tmp_path))
    write(tmp_path, ".r3v.yaml", bad)
    write(tmp_path, "Song.als", "x")
    p, err = Profile.load(str(tmp_path))
    assert err is not None and not p.from_file  # detected: status still works


def test_none_preset(tmp_path):
    p = Profile.parse(b"presets:\n  ./: none\n", str(tmp_path))
    assert not p.ignored("Backup/x.als", False)
