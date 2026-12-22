"""Undoing a version (R3V's undo commit): its changes taken back, what came
after kept."""

import os

import pytest

from abletoncommit.als.als import LiveSet
from abletoncommit.project import MergeConflict, MergeOptions, NothingToUndo, OlderVersion, R3VError, TouchedChanges
from abletoncommit.project.verify import verify

from ...conftest import assert_clean, read, write

VOL, PAN = "DeviceChain/Mixer/Volume/Manual", "DeviceChain/Mixer/Pan/Manual"
DECAY = "DeviceChain/DeviceChain/Devices/Reverb/DecayTime/Manual"


def _set(root, tid, path, value):
    ls = LiveSet.load(os.path.join(root, "Song.als"))
    ls.track_by_id()[tid].elem.find(path).set("Value", value)
    ls.save(os.path.join(root, "Song.als"))


def _get(root, tid, path):
    return LiveSet.load(os.path.join(root, "Song.als")).track_by_id()[tid].elem.find(path).attr("Value")


def _three(repo):
    """v2, then volume, then reverb decay on the bounce track: returns the
    middle version's id and the base values."""
    repo.snapshot("v2")
    vol0, decay0 = _get(repo.root, "14", VOL), _get(repo.root, "14", DECAY)
    _set(repo.root, "14", VOL, "0.25")
    mid = repo.snapshot("quieter").id
    _set(repo.root, "14", DECAY, "4000")
    repo.snapshot("longer reverb")
    return mid, vol0, decay0


def test_undo_the_middle_version(repo):
    mid, vol0, _ = _three(repo)
    head = repo.head()
    res = repo.undo_version(mid, "", MergeOptions())
    assert res["action"] == "undone" and res["undone"] == mid and res["from"] == head
    # Its setting goes back; what came after it stays.
    assert (_get(repo.root, "14", VOL), _get(repo.root, "14", DECAY)) == (vol0, "4000")
    m = repo.load(repo.head())
    assert m.parents == [head] and m.message == 'Undo "quieter"'
    assert_clean(repo)
    assert not verify(repo)["problems"]


def test_preview_names_files_and_changes_nothing(repo):
    mid, _, _ = _three(repo)
    before, head = open(os.path.join(repo.root, "Song.als"), "rb").read(), repo.head()
    p = repo.preview_undo(mid)
    assert p["action"] == "undo" and [c.path for c in p["changes"]] == ["Song.als"] and not p["conflicts"]
    assert p["message"] == 'Undo "quieter"'
    assert open(os.path.join(repo.root, "Song.als"), "rb").read() == before and repo.head() == head


def test_later_change_to_the_same_setting_is_a_choice(repo):
    mid, vol0, _ = _three(repo)
    _set(repo.root, "14", VOL, "0.7")  # changed again later
    repo.snapshot("louder again")
    p = repo.preview_undo(mid)
    (c,) = p["conflicts"]
    assert c.setting == "Mixer › Volume" and (c.ours_value, c.theirs_value) == ("-3.1 dB", _db(vol0))
    with pytest.raises(MergeConflict):
        repo.undo_version(mid, "", MergeOptions())
    assert_clean(repo)
    # Take back: the value before that version; keep current: as it is now.
    repo.undo_version(mid, "", MergeOptions("fail", {c.key: "theirs"}))
    assert _get(repo.root, "14", VOL) == vol0


def test_later_change_kept_when_chosen(repo):
    mid, _, _ = _three(repo)
    _set(repo.root, "14", VOL, "0.7")
    _set(repo.root, "14", PAN, "-0.5")
    repo.snapshot("louder again, panned")
    (c,) = repo.preview_undo(mid)["conflicts"]
    with pytest.raises(NothingToUndo):  # keeping the later value leaves nothing of it to take back
        repo.undo_version(mid, "", MergeOptions("fail", {c.key: "ours"}))


def test_undo_a_merge(repo):
    repo.snapshot("v2")
    vol0 = _get(repo.root, "14", VOL)
    repo.create_branch("idea")
    _set(repo.root, "14", VOL, "0.25")
    repo.snapshot("quieter")
    repo.switch_branch("main")
    write(repo.root, "notes.txt", "mix notes")
    repo.snapshot("notes")
    merged = repo.merge_branch("idea", "", MergeOptions())["saved"]
    assert _get(repo.root, "14", VOL) == "0.25"
    repo.undo_version(merged, "", MergeOptions())
    # What the merge brought in goes; main's own work stays.
    assert _get(repo.root, "14", VOL) == vol0 and read(repo.root, "notes.txt") == "mix notes"


def test_undo_keeps_uncommitted_set_changes(repo):
    mid, vol0, _ = _three(repo)
    _set(repo.root, "14", PAN, "-0.5")  # not committed
    res = repo.undo_version(mid, "", MergeOptions())
    assert res.get("kept_work")
    assert (_get(repo.root, "14", VOL), _get(repo.root, "14", PAN)) == (vol0, "-0.5")
    assert [c.path for c in repo.status()] == ["Song.als"]  # the pan: still uncommitted


def test_undo_refused_when_uncommitted_change_is_in_its_file(repo):
    repo.snapshot("v2")
    write(repo.root, "notes.txt", "a")
    mid = repo.snapshot("notes").id
    write(repo.root, "notes.txt", "b")  # not committed
    head = repo.head()
    with pytest.raises(TouchedChanges):
        repo.undo_version(mid, "", MergeOptions())
    assert repo.head() == head and read(repo.root, "notes.txt") == "b"


def test_refusals(repo):
    first = repo.snapshot("v2").id
    with pytest.raises(R3VError, match="first version"):
        repo.undo_version(first, "", MergeOptions())
    write(repo.root, "a.txt", "a")
    a = repo.snapshot("a").id
    repo.create_branch("idea")
    write(repo.root, "b.txt", "b")
    b = repo.snapshot("b").id
    repo.switch_branch("main")
    with pytest.raises(R3VError, match="isn't in the history"):
        repo.undo_version(b, "", MergeOptions())
    repo.undo_version(a, "", MergeOptions())
    assert not os.path.exists(os.path.join(repo.root, "a.txt"))
    with pytest.raises(NothingToUndo):
        repo.undo_version(a, "", MergeOptions())
    repo.goto(first, False)
    with pytest.raises(OlderVersion):
        repo.undo_version(a, "", MergeOptions())


def _db(v):
    from abletoncommit.diff.diff import db_text as db

    return db(v)
