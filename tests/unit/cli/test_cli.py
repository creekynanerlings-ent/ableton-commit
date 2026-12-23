# The command line: R3V's --json envelope, codes and exit statuses (ported
# from R3V cli/cli_test.go and branchjson_test.go where they run on one
# computer), and the text output.
import io
import json
import os
import shutil

import pytest

from dawcommit.cli import main as climain
from dawcommit.cli import output as o
from dawcommit.platform import livecheck

from ...conftest import LIVE, write


def run(*args, folder=None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    argv = list(args)
    if folder:
        argv = ["-C", folder] + argv
    code = climain.main(argv, out, err)
    return code, out.getvalue(), err.getvalue()


def js(*args, folder=None) -> tuple[int, dict]:
    code, out, _ = run(*args, "--json", folder=folder)
    return code, json.loads(out)


@pytest.fixture
def proj(new_project, monkeypatch):
    monkeypatch.setenv("R3V_AUTHOR", "yi")
    monkeypatch.setattr(livecheck, "open_set", lambda root: "")  # Live isn't running in tests
    root = new_project()
    assert js("init", folder=root)[0] == 0
    return root


def test_envelope_and_init(new_project, monkeypatch):
    monkeypatch.setenv("R3V_AUTHOR", "yi")
    root = new_project()
    code, r = js("init", folder=root)
    assert code == 0 and r["schema"] == 1 and r["ok"] and r["command"] == "init"
    assert r["result"]["project"] == "Song" and r["result"]["connected"] is False
    code, r = js("init", folder=root)
    assert code == 1 and not r["ok"] and r["error"]["code"] == "error" and r["error"]["exit"] == 1


def test_not_a_project(tmp_path):
    code, r = js("status", folder=str(tmp_path))
    assert code == 6 and r["error"]["code"] == "not_a_project" and r["error"]["hint"]


def test_usage_errors(proj):
    code, r = js("commit", folder=proj)  # no message
    assert code == 2 and r["error"]["code"] == "usage"
    code, r = js("frobnicate", folder=proj)
    assert code == 2 and r["error"]["code"] == "usage"
    code, r = js("merge", "x", "--resolve", "nonsense", folder=proj)
    assert code == 2 and r["error"]["code"] == "usage"
    code, _, _ = run("--help")
    assert code == 0


def test_status_commit_log(proj):
    code, r = js("status", folder=proj)
    res = r["result"]
    assert code == 0 and res["branch"] == "main" and res["version"] == "" and res["team"] is None
    assert {c["status"] for c in res["changes"]} == {"added"}
    code, r = js("commit", "-m", "First version", "-m", "The details.", folder=proj)
    res = r["result"]
    assert res["action"] == "local" and res["shared"] is False and res["warnings"][0]["code"] == "not_connected"
    first = res["saved"]
    assert first["message"] == "First version\n\nThe details." and first["parents"] == [] and first["made_on"] == "main"
    code, r = js("commit", "-m", "again", folder=proj)
    assert r["result"]["action"] == "nothing-changed" and r["result"]["saved"] is None
    shutil.copy(LIVE / "Split-A.als", os.path.join(proj, "Song.als"))
    code, r = js("status", folder=proj)
    (c,) = r["result"]["changes"]
    assert c["path"] == "Song.als" and c["status"] == "modified" and c["set_changes"] and c["weight"]
    js("commit", "-m", "Split A", folder=proj)
    code, r = js("log", folder=proj)
    vs = r["result"]["versions"]
    assert [v["message"] for v in vs] == ["Split A", "First version\n\nThe details."]
    assert vs[0]["branches"] == ["main"] and vs[1]["id"] == first["id"]
    code, r = js("log", "-n", "1", folder=proj)
    assert len(r["result"]["versions"]) == 1


def test_commit_paths(proj):
    js("commit", "-m", "first", folder=proj)
    write(proj, "a.txt", "a")
    write(proj, "b/c.txt", "c")
    code, r = js("commit", "-m", "b only", "b", folder=proj)
    assert code == 0
    code, r = js("status", folder=proj)
    assert [c["path"] for c in r["result"]["changes"]] == ["a.txt"]
    code, r = js("commit", "-m", "x", "nowhere", folder=proj)
    assert code == 2


def test_branches_switch_merge(proj):
    js("commit", "-m", "first", folder=proj)
    code, r = js("branch", "new", "idea", folder=proj)
    assert r["result"] == {"op": "new", "key": "idea", "name": "idea", "agent": False, "head": r["result"]["head"]}
    write(proj, "idea.txt", "x")
    js("commit", "-m", "idea work", folder=proj)
    code, r = js("branch", folder=proj)
    bs = {b["name"]: b for b in r["result"]["branches"]}
    assert bs["idea"]["current"] and not bs["main"]["current"] and bs["idea"]["latest"]["message"] == "idea work"
    write(proj, "draft.txt", "not committed")
    code, r = js("switch", "main", folder=proj)
    res = r["result"]
    assert res["branch"] == "main" and res["parked"]["branch"] == "idea" and res["parked"]["files"] == 1
    code, r = js("parked", folder=proj)
    assert [p["branch"] for p in r["result"]["parked"]] == ["idea"]
    code, r = js("merge", "idea", "--preview", folder=proj)
    assert r["result"]["action"] == "merge" and r["result"]["message"].startswith("Merge idea: 1 version")
    code, r = js("merge", "idea", folder=proj)
    assert code == 0 and r["result"]["action"] == "merged" and r["result"]["saved"]["parents"]
    code, r = js("switch", "nope", folder=proj)
    assert code == 1 and r["error"]["code"] == "error"
    code, r = js("switch", "ide", folder=proj)
    assert r["error"]["suggestion"] == "idea"


def test_merge_conflict_exit_and_resolve(proj):
    js("commit", "-m", "v2", folder=proj)
    js("branch", "new", "b", folder=proj)
    shutil.copy(LIVE / "Split-B.als", os.path.join(proj, "Song.als"))
    js("commit", "-m", "B", folder=proj)
    js("switch", "main", folder=proj)
    shutil.copy(LIVE / "Split-A.als", os.path.join(proj, "Song.als"))
    js("commit", "-m", "A", folder=proj)
    code, r = js("merge", "b", folder=proj)
    assert code == 3 and r["error"]["code"] == "merge_conflict"
    (c,) = r["error"]["conflicts"]
    assert c["key"].startswith("Song.als#track:14/") and c["can_keep_both"] is False
    assert c["setting"] == "automation" and c["ours_value"] == c["theirs_value"] == "added automation"
    code, r = js("merge", "b", "--resolve", c["key"] + "=theirs", folder=proj)
    assert code == 0 and r["result"]["action"] == "merged"


def test_merge_conflict_text_names_values_and_keys(proj):
    js("commit", "-m", "v2", folder=proj)
    js("branch", "new", "b", folder=proj)
    shutil.copy(LIVE / "Split-B.als", os.path.join(proj, "Song.als"))
    js("commit", "-m", "B", folder=proj)
    js("switch", "main", folder=proj)
    shutil.copy(LIVE / "Split-A.als", os.path.join(proj, "Song.als"))
    js("commit", "-m", "A", folder=proj)
    code, _, err = run("merge", "b", folder=proj)
    assert code == 3
    assert 'AudioTrack "5 Bounce + Reverb" › automation: yours added automation, theirs added automation' in err
    assert '--resolve "Song.als#track:14/' in err


def test_merge_whole_track_resolve_still_works(proj):
    js("commit", "-m", "v2", folder=proj)
    js("branch", "new", "b", folder=proj)
    shutil.copy(LIVE / "Split-B.als", os.path.join(proj, "Song.als"))
    js("commit", "-m", "B", folder=proj)
    js("switch", "main", folder=proj)
    shutil.copy(LIVE / "Split-A.als", os.path.join(proj, "Song.als"))
    js("commit", "-m", "A", folder=proj)
    code, r = js("merge", "b", "--resolve", "Song.als#track:14=both", folder=proj)
    assert code == 0 and any("kept both" in l for l in r["result"]["merged"])


def test_goto_and_back(proj):
    js("commit", "-m", "a", folder=proj)
    write(proj, "x.txt", "x")
    code, r = js("commit", "-m", "b", folder=proj)
    b = r["result"]["saved"]["id"]
    code, r = js("goto", "HEAD~1", folder=proj)
    assert r["result"]["older"] is True and not os.path.exists(os.path.join(proj, "x.txt"))
    code, r = js("status", folder=proj)
    assert r["result"]["on_older_version"] and r["result"]["latest"] == b
    code, r = js("commit", "-m", "no", folder=proj)
    write(proj, "y.txt", "y")
    code, r = js("commit", "-m", "no", folder=proj)
    assert r["error"]["code"] == "on_older_version"
    code, r = js("goto", "latest", "--force", folder=proj)
    assert r["result"]["older"] is False and os.path.exists(os.path.join(proj, "x.txt"))


def test_live_open_refuses(proj, monkeypatch):
    js("commit", "-m", "a", folder=proj)
    js("branch", "new", "idea", folder=proj)
    js("switch", "main", folder=proj)
    monkeypatch.setattr(livecheck, "open_set", lambda root: "Song.als")
    code, r = js("switch", "idea", folder=proj)
    assert code == 4 and r["error"]["code"] == "set_open_in_live" and r["error"]["set"] == "Song.als"
    monkeypatch.setattr(livecheck, "open_set", lambda root: "?")
    code, r = js("goto", "HEAD", folder=proj)
    assert code == 4 and "set" not in r["error"]
    code, r = js("switch", "idea", "--force", folder=proj)
    assert code == 0


def test_busy(proj):
    from dawcommit.project import Repo

    js("commit", "-m", "a", folder=proj)
    release = Repo.open(proj).lock(0, "test")
    try:
        write(proj, "x.txt", "x")
        code, r = js("--wait", "0.1", "commit", "-m", "x", folder=proj)
        assert code == 5 and r["error"]["code"] == "project_busy" and r["error"]["holder"]["command"] == "test"
        code, r = js("status", folder=proj)  # reading: as it is, busy
        assert code == 0 and r["result"]["busy"] is True
    finally:
        release()


def test_recovers_a_switch_left_half_way(proj):
    js("commit", "-m", "a", folder=proj)
    write(proj, "x.wav", "x")
    code, r = js("commit", "-m", "b", folder=proj)
    b = r["result"]["saved"]["id"]
    js("goto", "HEAD~1", folder=proj)
    # A switch to b stopped: the record says so, the files are partly b's.
    open(os.path.join(proj, ".r3v", "switching"), "w").write(b + "\n")
    write(proj, "x.wav", "x")
    code, r = js("status", folder=proj)
    assert r["result"]["recovered"]["action"] == "restored"
    assert r["result"]["changes"] == [] and not os.path.exists(os.path.join(proj, "x.wav"))


def test_diff(proj):
    write(proj, "lyrics.txt", "a\nb\n")
    js("commit", "-m", "a", folder=proj)
    write(proj, "lyrics.txt", "a\nB\n")
    shutil.copy(LIVE / "Split-A.als", os.path.join(proj, "Song.als"))
    code, r = js("diff", folder=proj)
    files = {f["path"]: f for f in r["result"]["files"]}
    assert files["lyrics.txt"]["added"] == 1 and files["lyrics.txt"]["removed"] == 1
    assert files["Song.als"]["kind"] == "set" and files["Song.als"]["set_changes"]
    code, r = js("commit", "-m", "b", folder=proj)
    code, r = js("diff", "--from", "HEAD~1", "--to", "HEAD", "lyrics.txt", folder=proj)
    assert [f["path"] for f in r["result"]["files"]] == ["lyrics.txt"]


def test_discard_and_verify_and_export(proj, tmp_path):
    js("commit", "-m", "a", folder=proj)
    write(proj, "junk.txt", "x")
    code, r = js("discard", "--preview", folder=proj)
    assert r["result"]["discarded"] == [{"path": "junk.txt", "status": "added"}] and os.path.exists(
        os.path.join(proj, "junk.txt"))
    js("discard", folder=proj)
    assert not os.path.exists(os.path.join(proj, "junk.txt"))
    code, r = js("verify", folder=proj)
    assert code == 0 and r["result"]["open_problems"] == 0 and r["result"]["versions"] == 1
    out = tmp_path / "copy"
    code, r = js("export", "HEAD", str(out), folder=proj)
    assert code == 0 and (out / "Song.als").exists()
    # Damage: verify says so (exit 1, code verify_problems).
    from dawcommit.project import Repo

    r0 = Repo.open(proj)
    h = next(iter(r0.store.list()))
    os.chmod(r0.store.path(h), 0o644)
    open(r0.store.path(h), "ab").write(b"damage")
    code, r = js("verify", folder=proj)
    assert code == 1 and r["error"]["code"] == "verify_problems" and r["error"]["details"]["problems"]


def test_branch_ops_json(proj):
    js("commit", "-m", "a", folder=proj)
    js("branch", "new", "idea", folder=proj)
    js("switch", "main", folder=proj)
    assert js("branch", "archive", "idea", folder=proj)[1]["result"] == {"op": "archive", "key": "idea"}
    assert [b["name"] for b in js("branch", "archived", folder=proj)[1]["result"]["archived"]] == ["idea"]
    assert js("branch", "unarchive", "idea", folder=proj)[1]["result"]["op"] == "unarchive"
    code, r = js("branch", "delete", "idea", folder=proj)
    assert code == 1 and "archive" in r["error"]["message"]
    code, r = js("branch", "new", folder=proj)
    assert code == 2


def test_text_output(proj):
    code, out, _ = run("status", folder=proj)
    assert code == 0 and "added" in out and "Song.als" in out
    run("commit", "-m", "first", folder=proj)
    code, out, _ = run("log", folder=proj)
    assert "first" in out and "you are here" in out
    code, out, err = run("switch", "nope", folder=proj)
    assert code == 1 and err.startswith("error:")
    code, out, _ = run("version")
    assert out.startswith("dcm ")


def test_no_json_for_serve(proj):
    code, r = js("serve", folder=proj)
    assert code == 2


def test_classify():
    from dawcommit.project import Busy, NotRepo
    from dawcommit.store.manifest import NewerFormatError

    assert o.classify(NotRepo()).exit == 6
    assert o.classify(Busy()).exit == 5
    assert o.classify(NewerFormatError()).code == "newer_version_needed"
    assert o.classify(ValueError("x")).code == "error"


def _bounce(proj, path, value):
    from dawcommit.als.als import LiveSet

    p = os.path.join(proj, "Song.als")
    ls = LiveSet.load(p)
    ls.track_by_id()["14"].elem.find(path).set("Value", value)
    ls.save(p)


def test_undo_preview_conflict_and_resolve(proj):
    vol = "DeviceChain/Mixer/Volume/Manual"
    js("commit", "-m", "v2", folder=proj)
    _bounce(proj, vol, "0.25")
    _, r = js("commit", "-m", "quieter", folder=proj)
    mid = r["result"]["saved"]["id"]
    _bounce(proj, vol, "0.7")
    js("commit", "-m", "louder", folder=proj)

    code, r = js("undo", mid[:8], "--preview", folder=proj)
    assert code == 0 and r["result"]["action"] == "undo" and r["result"]["message"] == 'Undo "quieter"'
    (c,) = r["result"]["conflicts"]
    assert c["setting"] == "Mixer › Volume" and c["ours_value"] == "-3.1 dB"

    code, r = js("undo", mid[:8], folder=proj)
    assert code == 3 and r["error"]["code"] == "merge_conflict"
    code, r = js("undo", mid[:8], "--resolve", c["key"] + "=theirs", folder=proj)
    assert code == 0 and r["result"]["action"] == "undone" and r["result"]["saved"]["message"] == 'Undo "quieter"'
    code, r = js("undo", "HEAD", "--preview", folder=proj)
    assert code == 0 and r["result"]["action"] == "undo"


def test_undo_nothing_left(proj):
    js("commit", "-m", "v2", folder=proj)
    write(proj, "a.txt", "a")
    _, r = js("commit", "-m", "a", folder=proj)
    a = r["result"]["saved"]["id"]
    assert js("undo", a, folder=proj)[0] == 0
    code, r = js("undo", a, folder=proj)
    assert code == 1 and r["error"]["code"] == "nothing_to_undo"
    code, r = js("undo", a, "--preview", folder=proj)
    assert code == 0 and r["result"]["action"] == "nothing"


def test_backup_save_and_collect(proj, tmp_path):
    js("commit", "-m", "a", folder=proj)
    code, r = js("backup", "HEAD", folder=proj)
    assert code == 0 and r["result"]["kind"] == "save"
    (f,) = r["result"]["files"]
    assert f.startswith(os.path.join(proj, "vc-backups") + os.sep) and os.path.exists(f)
    code, out, _ = run("backup", "main", folder=proj)
    assert code == 0 and out.startswith("saved ") and out.strip().endswith(" 2.als")
    out_dir = tmp_path / "collected"
    code, r = js("backup", "HEAD", "--collect", "--out", str(out_dir), folder=proj)
    assert code == 0 and r["result"]["kind"] == "collect" and r["result"]["folder"] == str(out_dir)
    assert (out_dir / "Song.als").exists() and r["result"]["files"] == [str(out_dir / "Song.als")]
    assert js("status", folder=proj)[1]["result"]["changes"] == []


def test_backup_collect_without_room(proj, tmp_path, monkeypatch):
    from dawcommit.project import checkout

    js("commit", "-m", "a", folder=proj)
    monkeypatch.setattr(checkout, "free_space", lambda folder: 0)
    code, out, err = run("backup", "HEAD", "--collect", "--out", str(tmp_path / "c"), folder=proj)
    assert code != 0 and "not enough disk space" in err and not (tmp_path / "c").exists()


def test_export_is_backup_collect(proj, tmp_path):
    js("commit", "-m", "a", folder=proj)
    code, r = js("export", "HEAD", folder=proj)
    assert code == 0 and r["command"] == "export" and r["result"]["kind"] == "collect"
    first = r["result"]["folder"]
    code, r = js("export", "HEAD", folder=proj)  # the same version again: a free name, not a failure
    assert code == 0 and r["result"]["folder"] == first.removesuffix(" Project") + " 2 Project"
    assert os.path.exists(os.path.join(r["result"]["folder"], "Song.als"))


def test_show_lists_what_a_version_changed(proj):
    js("commit", "-m", "a", folder=proj)
    os.makedirs(os.path.join(proj, "Stems"))
    shutil.move(os.path.join(proj, "Samples"), os.path.join(proj, "Stems", "Samples"))
    write(proj, "notes.txt", "hi")
    js("commit", "-m", "moved", folder=proj)
    code, r = js("show", "HEAD", folder=proj)
    assert code == 0 and r["result"]["version"]["message"] == "moved"
    ch = {c["path"]: c for c in r["result"]["changes"]}
    assert ch["notes.txt"]["status"] == "added"
    moved = [c for c in ch.values() if c["status"] == "renamed"]
    assert moved and all(c["from"].startswith("Samples/") and c["path"].startswith("Stems/Samples/") for c in moved)
    assert not any(c["status"] == "deleted" for c in ch.values())  # (moves are paired, not delete + add)


def test_log_file_follows_a_file_through_a_move(proj):
    write(proj, "a.txt", "1")
    js("commit", "-m", "one", folder=proj)
    write(proj, "a.txt", "2")
    js("commit", "-m", "two", folder=proj)
    os.rename(os.path.join(proj, "a.txt"), os.path.join(proj, "b.txt"))
    js("commit", "-m", "three", folder=proj)
    code, r = js("log", "--file", "b.txt", folder=proj)
    assert code == 0 and r["result"]["file"] == "b.txt"
    h = r["result"]["history"]
    assert [(e["status"], e["path"], e["version"]["message"]) for e in h] == [
        ("renamed", "b.txt", "three"), ("modified", "a.txt", "two"), ("added", "a.txt", "one")]
    assert h[0]["from"] == "a.txt"


def test_keep_makes_an_older_version_the_latest(proj):
    write(proj, "a.txt", "old")
    js("commit", "-m", "old", folder=proj)
    write(proj, "a.txt", "new")
    js("commit", "-m", "new", folder=proj)
    assert js("keep", "-m", "x", folder=proj)[1]["error"]["message"] == "the project is already on its latest version"
    js("goto", "HEAD~1", folder=proj)
    assert js("keep", folder=proj)[0] == 2  # a message is needed
    code, r = js("keep", "-m", "back to old", folder=proj)
    assert code == 0 and r["result"]["action"] == "local"
    st = js("status", folder=proj)[1]["result"]
    assert not st["on_older_version"] and st["changes"] == []
    log = js("log", folder=proj)[1]["result"]["versions"]
    assert [v["message"] for v in log[:3]] == ["back to old", "new", "old"]  # nothing lost
    with open(os.path.join(proj, "a.txt")) as f:
        assert f.read() == "old"


def test_check_lists_sets_plugins_and_samples(proj):
    write(proj, "Samples/kick.wav.asd", "analysis")  # (left out by the rules, file by file)
    code, r = js("check", folder=proj)
    assert code == 0
    res = r["result"]
    (s,) = res["sets"]
    assert s["path"] == "Song.als" and s["creator"].startswith("Ableton Live ") and s["version"]
    assert {"name": "Vital", "format": "VST3"} in s["plugins"]
    sm = res["samples"]
    assert sm["in_project"] >= 1 and sm["packs"] and sm["pack_refs"] >= len(sm["packs"])
    assert res["files"] > 0 and res["ignored"] == 1 and res["ignored_bytes"] == len("analysis")
    # A sample gone from the project is reported missing.
    for d, _, fs in os.walk(os.path.join(proj, "Samples")):
        for f in fs:
            os.remove(os.path.join(d, f))
    sm = js("check", folder=proj)[1]["result"]["samples"]
    assert sm["missing"] and sm["in_project"] == 0
    code, out, _ = run("check", folder=proj)
    assert "plugin Vital (VST3)" in out and "missing:" in out


def test_status_says_which_live_saved_a_set(proj):
    js("commit", "-m", "a", folder=proj)
    with open(os.path.join(proj, "Song.als"), "ab") as f:
        f.write(b"")  # (unchanged content: no change)
    shutil.copy(os.path.join(proj, "Song.als"), os.path.join(proj, "Other.als"))
    (c,) = [c for c in js("status", folder=proj)[1]["result"]["changes"] if c["path"] == "Other.als"]
    assert c["live"].startswith("Ableton Live 12")


def test_rules_needing_a_newer_r3v_are_refused(proj):
    write(proj, ".r3v.yaml", 'requires: "9.0"\n')
    write(proj, "a.txt", "1")
    code, r = js("commit", "-m", "a", folder=proj)
    assert code != 0 and "needs R3V 9.0 or later" in r["error"]["message"]
    write(proj, ".r3v.yaml", 'requires: "0.3"\n')
    assert js("commit", "-m", "a", folder=proj)[0] == 0


# --- the branching commands' plain-text output, and the paths --json tests
# above don't take ---


def test_branch_text_new_from_and_delete(proj):
    js("commit", "-m", "first mix", folder=proj)
    write(proj, "x.txt", "x")
    js("commit", "-m", "louder", folder=proj)
    code, out, _ = run("branch", folder=proj)
    assert code == 0 and out.startswith("* main") and "louder" in out

    code, r = js("branch", "new", "old idea", "--from", "HEAD~1", folder=proj)
    res = r["result"]
    assert code == 0 and res["from"] == "HEAD~1" and res["move"]["branch"] == "old idea"
    assert not os.path.exists(os.path.join(proj, "x.txt"))  # the files are the older version's
    code, out, _ = run("branch", "new", "another", folder=proj)
    assert "started branch another at" in out

    js("switch", "main", folder=proj)
    js("branch", "archive", "old idea", folder=proj)
    code, r = js("branch", "delete", "old idea", folder=proj)
    assert code == 0 and r["result"] == {"op": "delete", "key": "old idea"}
    code, out, _ = run("branch", "archived", folder=proj)
    assert "old idea" not in out


def test_switch_text_says_what_was_parked_and_brought_back(proj):
    js("commit", "-m", "a", folder=proj)
    js("branch", "new", "idea", folder=proj)
    write(proj, "draft.txt", "not committed")
    code, out, _ = run("switch", "main", folder=proj)
    assert code == 0 and out.startswith("on main, version ")
    assert "parked your changes (1 file(s))" in out
    code, out, _ = run("switch", "idea", folder=proj)
    assert "brought back the changes parked here (1 file(s))" in out


def test_merge_text_preview_merged_and_nothing_new(proj):
    js("commit", "-m", "a", folder=proj)
    js("branch", "new", "idea", folder=proj)
    write(proj, "idea.txt", "x")
    js("commit", "-m", "wip", folder=proj)
    js("switch", "main", folder=proj)
    code, r = js("merge", "idea", "--preview", folder=proj)
    assert r["result"]["versions"][0]["wip"] is True  # an unfinished-looking version is marked
    code, out, _ = run("merge", "idea", "--preview", folder=proj)
    assert code == 0 and "1 version(s) come in" in out and "added" in out and "idea.txt" in out
    code, out, _ = run("merge", "idea", folder=proj)
    assert code == 0 and out.startswith("merged idea: version ")
    code, out, _ = run("merge", "idea", folder=proj)
    assert "idea has nothing new for you" in out


def test_merge_preview_text_lists_conflicts_with_keys(proj):
    js("commit", "-m", "v2", folder=proj)
    js("branch", "new", "b", folder=proj)
    shutil.copy(LIVE / "Split-B.als", os.path.join(proj, "Song.als"))
    js("commit", "-m", "B", folder=proj)
    js("switch", "main", folder=proj)
    shutil.copy(LIVE / "Split-A.als", os.path.join(proj, "Song.als"))
    js("commit", "-m", "A", folder=proj)
    code, out, _ = run("merge", "b", "--preview", folder=proj)
    assert code == 0 and "  ! " in out and "(key Song.als#track:14/" in out
    assert "modified  Song.als" in out  # the file it changes, whichever way it is settled


def test_undo_text(proj):
    vol = "DeviceChain/Mixer/Volume/Manual"
    js("commit", "-m", "v2", folder=proj)
    _bounce(proj, vol, "0.25")
    _, r = js("commit", "-m", "quieter", folder=proj)
    mid = r["result"]["saved"]["id"][:8]
    _bounce(proj, vol, "0.7")
    js("commit", "-m", "louder", folder=proj)
    code, out, _ = run("undo", mid, "--preview", folder=proj)
    assert code == 0 and f"undoing {mid}" in out and "changes 1 file(s)" in out and "(key " in out
    code, r = js("undo", mid, "--preview", folder=proj)
    key = r["result"]["conflicts"][0]["key"]
    code, out, _ = run("undo", mid, "--resolve", key + "=theirs", folder=proj)
    assert code == 0 and out.startswith(f"undid {mid}") and "took theirs" in out
    code, out, _ = run("undo", mid, "--preview", folder=proj)
    assert "nothing to undo" in out


def test_parked_on_an_older_version_by_branch_at_version(proj):
    js("commit", "-m", "a", folder=proj)
    write(proj, "x.txt", "x")
    js("commit", "-m", "b", folder=proj)
    _, r = js("goto", "HEAD~1", folder=proj)
    older = r["result"]["to"]
    write(proj, "draft.txt", "d")
    js("goto", "latest", folder=proj)
    code, out, _ = run("parked", folder=proj)
    assert f"main@{older[:10]}  1 file(s)" in out
    assert run("parked", "bring", folder=proj)[0] == 2  # which parked changes?

    code, r = js("parked", "bring", f"main@{older[:8]}", folder=proj)
    assert code == 0 and r["result"]["op"] == "bring" and r["result"]["at"] == older
    assert os.path.exists(os.path.join(proj, "draft.txt"))
    js("commit", "-m", "with the draft", folder=proj)

    js("goto", "HEAD~1", folder=proj)
    write(proj, "draft2.txt", "d")
    js("goto", "latest", folder=proj)
    code, out, _ = run("parked", "discard", "main@HEAD~1", folder=proj)
    assert code == 0 and "discarded the changes parked on main@HEAD~1" in out
    assert js("parked", folder=proj)[1]["result"]["parked"] == []


def test_discard_only_the_paths_named(proj):
    js("commit", "-m", "a", folder=proj)
    write(proj, "Samples/a.wav", "a")
    write(proj, "b.txt", "b")
    code, r = js("discard", "Samples", folder=proj)
    assert code == 0 and [c["path"] for c in r["result"]["discarded"]] == ["Samples/a.wav"]
    assert not os.path.exists(os.path.join(proj, "Samples", "a.wav"))
    assert os.path.exists(os.path.join(proj, "b.txt"))
