# Branches on this computer, parking, merging. Ported in spirit from R3V
# internal/project (parked_test, mergework_test, mergebase_test's lane
# story, branch_test) where those run against a team: here the branches are
# local.
import os
import shutil

import pytest

from abletoncommit.als.als import LiveSet
from abletoncommit.project import MergeConflict, MergeOptions, NoBranch, ParkedHere, R3VError, Repo, TouchedChanges
from abletoncommit.project.branches import check_branch_name, closest_name
from abletoncommit.project.merging import theirs_name

from ...conftest import LIVE, assert_clean, read, tree_files, write


def snap(r, msg):
    return r.snapshot(msg)


# --- branches ---


def test_create_switch_and_list(repo):
    with pytest.raises(R3VError, match="first version"):
        repo.create_branch("idea")
    a = snap(repo, "a")
    head = repo.create_branch("idea")
    assert head == a.id and repo.branch_heads() == {"main": a.id, "idea": a.id}
    with pytest.raises(R3VError, match="already exists"):
        repo.create_branch("IDEA")
    repo.switch_branch("idea")
    assert repo.branch_name() == "idea"
    write(repo.root, "idea.txt", "x")
    b = snap(repo, "on idea")
    assert b.branch == "idea" and repo.branch_heads()["idea"] == b.id and repo.branch_heads()["main"] == a.id
    repo.switch_branch("main")
    assert not os.path.exists(os.path.join(repo.root, "idea.txt")) and repo.head() == a.id
    assert Repo.open(repo.root).branch_name() == "main"
    with pytest.raises(NoBranch) as e:
        repo.switch_branch("ideas")
    assert e.value.suggestion == "idea"


def test_branch_from(repo):
    a = snap(repo, "a")
    write(repo.root, "x.txt", "x")
    b = snap(repo, "b")
    assert repo.create_branch("old", from_=a.id[:8]) == a.id
    assert repo.create_branch("copy", from_="main") == b.id


def test_archive_unarchive_delete(repo):
    snap(repo, "a")
    repo.create_branch("idea")
    with pytest.raises(R3VError, match="main"):
        repo.archive_branch("main")
    repo.switch_branch("idea")
    with pytest.raises(R3VError, match="you are on"):
        repo.archive_branch("idea")
    repo.switch_branch("main")
    with pytest.raises(R3VError, match="archive"):
        repo.delete_branch("idea")
    repo.archive_branch("idea")
    assert "idea" not in repo.branch_heads() and [b["name"] for b in repo.archived_branches()] == ["idea"]
    repo.unarchive_branch("idea")
    assert "idea" in repo.branch_heads()
    repo.archive_branch("idea")
    repo.delete_branch("idea")
    assert repo.archived_branches() == [] and "idea" not in repo.branch_heads()


@pytest.mark.parametrize("bad", ["", "a/b", "a\\b", "x:y", "what?", ".", "..", "trailing.", "a\x01b"])
def test_bad_branch_names(bad):
    with pytest.raises(R3VError):
        check_branch_name(bad)


def test_unicode_branch_name(repo):
    snap(repo, "a")
    repo.create_branch("Mia 的主歌")
    repo.switch_branch("Mia 的主歌")
    write(repo.root, "x.txt", "x")
    assert snap(repo, "x").branch == "Mia 的主歌"


def test_closest_name():
    assert closest_name("lane/design", ["main", "lane-design"]) == "lane-design"
    assert closest_name("mian", ["main", "idea"]) == "main"
    assert closest_name("zzzzzz", ["main"]) == ""


# --- parking ---


def _two_versions(repo):
    write(repo.root, "notes.txt", "one")
    write(repo.root, "Docs/old.txt", "old")
    v1 = snap(repo, "v1")
    write(repo.root, "notes.txt", "two")
    v2 = snap(repo, "v2")
    repo.checkout(v2.id, False)  # (sets relinked, as a switch leaves them)
    return v1, v2


def _changes_on(root):
    write(root, "notes.txt", "mine")
    write(root, "Samples/new.wav", os.urandom(120 << 10))
    os.remove(os.path.join(root, "Docs", "old.txt"))
    os.rmdir(os.path.join(root, "Docs"))


def test_parked_while_on_an_older_version(repo):
    """Going away parks the changes where they were made; coming back brings
    them back."""
    v1, v2 = _two_versions(repo)
    _changes_on(repo.root)
    mine = tree_files(repo.root)
    _, _, park = repo.goto(v1.id, False)
    assert repo.head() == v1.id and read(repo.root, "notes.txt") == "one"
    assert_clean(repo)
    (p,) = repo.parked_sets()
    assert (p["branch"], p["at"], p["base"], p["files"]) == ("main", "", v2.id, 3)
    assert park["parked"] and not park.get("restored")
    # Changes made on v1 wait there when going back.
    write(repo.root, "notes.txt", "on one")
    _, _, park = repo.goto("latest", False)
    assert tree_files(repo.root) == mine and repo.head() == v2.id and not repo.on_older_version()
    assert park["restored"] and park["parked"]["at"] == v1.id
    assert repo.parked_at("main", v1.id) and repo.parked_at("main", "") is None
    # And come back with v1.
    write(repo.root, "notes.txt", "two")
    repo.goto(v1.id, False)
    assert read(repo.root, "notes.txt") == "on one"
    assert repo.parked_at("main", v1.id) is None
    assert len(Repo.open(repo.root).parked_sets()) == 1


def test_switching_parks_per_branch(repo):
    snap(repo, "a")
    repo.create_branch("idea")
    write(repo.root, "draft.txt", "on idea")
    out = repo.switch_branch("main")
    assert out["park"]["parked"]["branch"] == "idea"
    assert not os.path.exists(os.path.join(repo.root, "draft.txt"))
    out = repo.switch_branch("idea")
    assert out["park"]["restored"] and read(repo.root, "draft.txt") == "on idea"
    assert repo.parked_sets() == []


def test_switching_back_clears_the_parked_record_with_spaces_in_the_name(repo):
    """A local branch may have spaces ("faster idea"): bringing its parked
    changes back must still drop their record (found in Live)."""
    snap(repo, "a")
    repo.create_branch("faster idea")
    write(repo.root, "draft.txt", "on idea")
    repo.switch_branch("main")
    assert [p["branch"] for p in repo.parked_sets()] == ["faster idea"]
    out = repo.switch_branch("faster idea")
    assert out["park"]["restored"] and read(repo.root, "draft.txt") == "on idea"
    assert repo.parked_sets() == []


def test_parked_here_already(repo):
    v1, v2 = _two_versions(repo)
    write(repo.root, "notes.txt", "a")
    repo.goto(v1.id, False)
    # Back on the latest, with the set parked there waiting (a conflict) and new changes.
    p = repo.parked_at("main", "")
    os.makedirs(os.path.join(repo.dir, "parked"), exist_ok=True)
    repo.goto("latest", True)  # force: the parked set stays
    repo._write_parked(p)
    write(repo.root, "notes.txt", "b")
    with pytest.raises(ParkedHere):
        repo.goto(v1.id, False)


def test_bring_and_discard_parked(repo):
    snap(repo, "a")
    repo.create_branch("idea")
    write(repo.root, "draft.txt", "made on the wrong branch")
    repo.switch_branch("main")
    assert repo.parked_at("idea", "")
    repo.bring_parked("idea", "", MergeOptions())
    assert read(repo.root, "draft.txt") == "made on the wrong branch" and repo.parked_sets() == []
    assert [c.path for c in repo.status()] == ["draft.txt"]
    os.remove(os.path.join(repo.root, "draft.txt"))
    repo.switch_branch("idea")
    write(repo.root, "draft.txt", "again")
    repo.switch_branch("main")
    p = repo.parked_at("idea", "")
    repo.discard_parked("idea", "")
    assert repo.parked_sets() == [] and not repo.has_snapshot(p["version"])
    with pytest.raises(R3VError, match="nothing is parked"):
        repo.discard_parked("idea", "")


def test_parked_brought_back_merged(repo):
    """Changes parked on a branch that moved on since come back merged with
    the versions since."""
    write(repo.root, "a.txt", "a1\n")
    write(repo.root, "b.txt", "b1\n")
    snap(repo, "v1")
    repo.create_branch("idea")
    write(repo.root, "a.txt", "a2, parked\n")
    repo.switch_branch("main")
    write(repo.root, "b.txt", "b2\n")
    v2 = snap(repo, "b2 on main")
    repo.set_branch_head("idea", v2.id)  # idea moved on meanwhile (to v2)
    out = repo.switch_branch("idea")
    assert out["park"]["restored"] and out["park"]["merged"]
    assert read(repo.root, "a.txt") == "a2, parked\n" and read(repo.root, "b.txt") == "b2\n"
    assert [c.path for c in repo.status()] == ["a.txt"]


# --- merging ---


def test_merge_takes_theirs_and_fast_merges(repo):
    a = snap(repo, "a")
    repo.create_branch("idea")
    shutil.copy(LIVE / "Split-A.als", os.path.join(repo.root, "Song.als"))
    write(repo.root, "idea.txt", "x")
    b = snap(repo, "idea: Split-A")
    repo.switch_branch("main")
    prev = repo.preview_merge("idea")
    assert prev["action"] == "merge" and [m.id for m in prev["versions"]] == [b.id]
    assert prev["same_files_as"] == b.id and not prev["conflicts"]
    res = repo.merge_branch("idea", "", MergeOptions())
    assert res["action"] == "merged" and res["same_files_as"] == b.id
    m = repo.load(repo.head())
    assert m.parents == [a.id, b.id] and m.message == "Merge idea: 1 version\n- idea: Split-A"
    assert read(repo.root, "idea.txt") == "x"
    assert_clean(repo)
    again = repo.merge_branch("idea", "", MergeOptions())
    assert again["action"] == "up-to-date"


def test_merge_sets_track_by_track(repo):
    """Both branches changed the set: merged track by track (R3V's Split-A
    and Split-B, both made in Live from v2)."""
    snap(repo, "v2")
    repo.create_branch("b")
    shutil.copy(LIVE / "Split-B.als", os.path.join(repo.root, "Song.als"))
    snap(repo, "split B")
    repo.switch_branch("main")
    shutil.copy(LIVE / "Split-A.als", os.path.join(repo.root, "Song.als"))
    snap(repo, "split A")
    with pytest.raises(MergeConflict) as e:
        repo.merge_branch("b", "", MergeOptions())
    (c,) = e.value.conflicts
    assert c.key.startswith("Song.als#track:14/") and not c.can_keep_both
    assert c.unit == 'AudioTrack "5 Bounce + Reverb"' and c.setting == "automation"
    assert_clean(repo)  # a merge that stops changes nothing
    res = repo.merge_branch("b", "", MergeOptions("fail", {"Song.als#track:14": "both"}))
    assert any("kept both" in l for l in res["merged"])
    names = {t.name for t in LiveSet.load(os.path.join(repo.root, "Song.als")).tracks()}
    assert "# Bounce + Reverb [theirs]" in names
    assert_clean(repo)


def _set_value(root, tid, path, value):
    ls = LiveSet.load(os.path.join(root, "Song.als"))
    ls.track_by_id()[tid].elem.find(path).set("Value", value)
    ls.save(os.path.join(root, "Song.als"))


def _get_value(root, tid, path):
    return LiveSet.load(os.path.join(root, "Song.als")).track_by_id()[tid].elem.find(path).attr("Value")


VOL, PAN = "DeviceChain/Mixer/Volume/Manual", "DeviceChain/Mixer/Pan/Manual"
DECAY = "DeviceChain/DeviceChain/Devices/Reverb/DecayTime/Manual"


def test_merge_with_uncommitted_set_changes(repo):
    """Live re-saves the set all the time: its uncommitted changes don't stop
    a merge, they're merged in too (found in Live: every merge refused)."""
    snap(repo, "v2")
    repo.create_branch("idea")
    _set_value(repo.root, "14", VOL, "0.25")  # the branch: the bounce track's volume
    snap(repo, "quieter")
    repo.switch_branch("main")
    _set_value(repo.root, "14", DECAY, "4000")  # main: its reverb, committed
    snap(repo, "longer reverb")
    _set_value(repo.root, "14", PAN, "-0.5")  # main: its pan, not committed
    res = repo.merge_branch("idea", "", MergeOptions())
    assert res["action"] == "merged" and res.get("kept_work")
    assert (_get_value(repo.root, "14", VOL), _get_value(repo.root, "14", DECAY),
            _get_value(repo.root, "14", PAN)) == ("0.25", "4000", "-0.5")
    # The pan is still an uncommitted change, on top of the merge.
    m = repo.load(repo.head())
    assert len(m.parents) == 2 and [c.path for c in repo.status()] == ["Song.als"]
    snap(repo, "pan")
    assert _get_value(repo.root, "14", PAN) == "-0.5"


def test_merge_refused_when_uncommitted_set_change_clashes(repo):
    snap(repo, "v2")
    repo.create_branch("idea")
    _set_value(repo.root, "14", VOL, "0.25")
    snap(repo, "quieter")
    repo.switch_branch("main")
    _set_value(repo.root, "14", VOL, "0.7")  # the same value, not committed
    before = open(os.path.join(repo.root, "Song.als"), "rb").read()
    head = repo.head()
    with pytest.raises(TouchedChanges) as e:
        repo.merge_branch("idea", "", MergeOptions())
    assert e.value.paths == ["Song.als"]
    assert repo.head() == head and open(os.path.join(repo.root, "Song.als"), "rb").read() == before
    assert not os.path.exists(os.path.join(repo.dir, "branches", "main")) or repo.branch_heads()["main"] == head


def test_merge_text_line_by_line_and_hunks(repo):
    write(repo.root, "lyrics.txt", "a\nb\nc\nd\n")
    snap(repo, "v1")
    repo.create_branch("idea")
    write(repo.root, "lyrics.txt", "a\nb\nc\nD\n")
    snap(repo, "idea: D")
    repo.switch_branch("main")
    write(repo.root, "lyrics.txt", "A\nb\nc\nd\n")
    snap(repo, "main: A")
    repo.merge_branch("idea", "", MergeOptions())
    assert read(repo.root, "lyrics.txt") == "A\nb\nc\nD\n"
    # The same line both ways: a hunk to decide.
    repo.switch_branch("idea")
    write(repo.root, "lyrics.txt", "a\nIDEA\nc\nD\n")
    snap(repo, "idea: b")
    repo.switch_branch("main")
    write(repo.root, "lyrics.txt", "A\nMAIN\nc\nD\n")
    snap(repo, "main: b")
    with pytest.raises(MergeConflict) as e:
        repo.merge_branch("idea", "", MergeOptions())
    (c,) = e.value.conflicts
    assert c.key == "text:lyrics.txt#1" and c.hunk == 1 and c.ours["text"].startswith("A\nMAIN")
    repo.merge_branch("idea", "", MergeOptions("fail", {"text:lyrics.txt#1": "theirs"}))
    assert read(repo.root, "lyrics.txt") == "a\nIDEA\nc\nD\n"


def test_merge_whole_files(repo):
    write(repo.root, "cover.bin", b"\x00one")
    snap(repo, "v1")
    repo.create_branch("idea")
    write(repo.root, "cover.bin", b"\x00idea")
    snap(repo, "idea")
    repo.switch_branch("main")
    write(repo.root, "cover.bin", b"\x00main")
    snap(repo, "main")
    with pytest.raises(MergeConflict) as e:
        repo.merge_branch("idea", "", MergeOptions())
    assert e.value.conflicts[0].key == "file:cover.bin"
    repo.merge_branch("idea", "", MergeOptions("both"))
    assert open(os.path.join(repo.root, "cover (theirs).bin"), "rb").read() == b"\x00idea"
    assert open(os.path.join(repo.root, "cover.bin"), "rb").read() == b"\x00main"


def test_merge_keeps_unrelated_changes(repo):
    """Uncommitted changes stay when the merge touches other files."""
    write(repo.root, "a.txt", "a")
    write(repo.root, "mine.txt", "1")
    snap(repo, "v1")
    repo.create_branch("idea")
    write(repo.root, "a.txt", "a from idea")
    snap(repo, "idea")
    repo.switch_branch("main")
    write(repo.root, "mine.txt", "2, not committed")
    res = repo.merge_branch("idea", "", MergeOptions())
    assert res["kept_work"] and read(repo.root, "a.txt") == "a from idea"
    assert read(repo.root, "mine.txt") == "2, not committed"
    assert [(c.path, c.status) for c in repo.status()] == [("mine.txt", "modified")]


def test_merge_refuses_touched_changes(repo):
    write(repo.root, "a.txt", "a")
    snap(repo, "v1")
    repo.create_branch("idea")
    write(repo.root, "a.txt", "a from idea")
    snap(repo, "idea")
    repo.switch_branch("main")
    write(repo.root, "a.txt", "a, mine, not committed")
    head = repo.head()
    with pytest.raises(TouchedChanges) as e:
        repo.merge_branch("idea", "", MergeOptions())
    assert e.value.paths == ["a.txt"] and repo.head() == head
    assert read(repo.root, "a.txt") == "a, mine, not committed"


def test_merge_lane_again_after_it_took_main_in(repo):
    """Main's later changes are neither added twice nor undone when a lane
    that took main in is merged again (the merge base)."""
    root = repo.root

    def merge(name):
        repo.merge_branch(name, "", MergeOptions())

    write(root, "src/api.ts", "export function a() {}\n")
    write(root, "schema.json", '{\n  "v": 1\n}\n')
    snap(repo, "main: api, schema")
    repo.create_branch("lane")
    write(root, "src/lane.ts", "export const lane = 1\n")
    snap(repo, "lane: its file")
    repo.switch_branch("main")
    merge("lane")
    write(root, "src/api.ts", "export function a() {}\n\nexport function b() {\n  return 2\n}\n")
    write(root, "schema.json", '{\n  "v": 2\n}\n')
    snap(repo, "main: b(), schema v2")
    repo.switch_branch("lane")
    merge("main")
    write(root, "src/lane.ts", "export const lane = 2\n")
    snap(repo, "lane: goes on")
    repo.switch_branch("main")
    write(root, "schema.json", '{\n  "v": 3\n}\n')
    snap(repo, "main: schema v3")
    merge("lane")
    assert read(root, "src/api.ts") == "export function a() {}\n\nexport function b() {\n  return 2\n}\n"
    assert read(root, "schema.json") == '{\n  "v": 3\n}\n'
    assert read(root, "src/lane.ts") == "export const lane = 2\n"


def test_changes_follow_a_move(repo):
    """One branch moves a file, the other changes it where it was: the change
    follows the file."""
    lyrics = "line 1\nline 2\nline 3\nline 4\nline 5\nline 6\nline 7\nline 8\n"
    write(repo.root, "Notes/lyrics.txt", lyrics)
    snap(repo, "first")
    repo.create_branch("edit")
    edited = lyrics.replace("line 7", "line seven")
    write(repo.root, "Notes/lyrics.txt", edited)
    snap(repo, "better line 7")
    repo.switch_branch("main")
    os.makedirs(os.path.join(repo.root, "Words"))
    os.rename(os.path.join(repo.root, "Notes/lyrics.txt"), os.path.join(repo.root, "Words/lyrics.txt"))
    os.rmdir(os.path.join(repo.root, "Notes"))
    snap(repo, "tidy up")
    res = repo.merge_branch("edit", "", MergeOptions())
    assert read(repo.root, "Words/lyrics.txt") == edited
    assert not os.path.exists(os.path.join(repo.root, "Notes"))
    assert any("follow" in l for l in res["merged"])


def test_theirs_name():
    taken = {"a.wav", "a (theirs).wav"}
    assert theirs_name("a.wav", taken) == "a (theirs 2).wav"
    assert theirs_name("dir/b", set()) == "dir/b (theirs)"


def test_branch_from_an_older_version_then_merge(repo):
    """The plug-in's "Start a branch from here": on an older version merging
    is refused; a branch started there can merge right away, and the branch
    it came from keeps its newer versions."""
    a = snap(repo, "a")
    write(repo.root, "late.txt", "late")
    b = snap(repo, "b")
    repo.create_branch("idea", from_=a.id)
    repo.switch_branch("idea")
    write(repo.root, "idea.txt", "idea")
    c = snap(repo, "on idea")
    repo.switch_branch("main")
    repo.goto(a.id, False)
    assert repo.on_older_version()
    with pytest.raises(R3VError, match="older version"):
        repo.merge_branch("idea", "", MergeOptions())
    assert repo.create_branch("from a") == a.id
    assert repo.branch_name() == "from a" and not repo.on_older_version()
    r = repo.merge_branch("idea", "", MergeOptions())
    assert r["action"] == "merged" and repo.load(r["saved"]).parents == [a.id, c.id]
    assert read(repo.root, "idea.txt") == "idea" and not os.path.exists(os.path.join(repo.root, "late.txt"))
    assert repo.branch_heads()["main"] == b.id
