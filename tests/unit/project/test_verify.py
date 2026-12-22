# acm verify: the history on this computer read again, each kind of damage
# reported (R3V internal/project/verify.go, its local part).
import os

from abletoncommit.project.verify import verify

from ...conftest import write


def kinds(res) -> list[str]:
    return sorted(p["kind"] for p in res["problems"])


def two_versions(repo):
    write(repo.root, "notes.txt", "one")
    a = repo.snapshot("one")
    write(repo.root, "notes.txt", "two")
    b = repo.snapshot("two")
    return a, b


def test_a_sound_history(repo):
    a, b = two_versions(repo)
    res = verify(repo)
    assert res["problems"] == [] and res["open_problems"] == 0
    assert res["versions"] == 2 and res["in_history"] == 2 and res["other_versions"] == 0
    assert res["local_files"] > 0 and res["local_bytes"] > 0 and res["folder_lists"] > 0
    assert res["summary"].startswith("No problems: 2 versions")


def test_a_damaged_stored_file(repo):
    two_versions(repo)
    h = next(iter(repo.store.list()))
    with open(repo.store.path(h), "r+b") as f:
        f.write(b"\x00garbage")
    res = verify(repo)
    (p,) = res["problems"]
    assert p["kind"] == "damaged_file" and p["id"] == h and "hashes to" in p["detail"]
    assert res["summary"].startswith("1 problem(s)")


def test_a_file_neither_stored_nor_in_the_folder(repo):
    a, b = two_versions(repo)
    old = repo.load(a.id).file_map()["notes.txt"].hash  # "one": gone from the folder too
    if repo.store.has(old):
        os.remove(repo.store.path(old))
    res = verify(repo)
    assert [(p["kind"], p["path"]) for p in res["problems"]] == [("missing_file", "notes.txt")]


def test_a_file_only_in_the_folder_is_fine(repo):
    a, b = two_versions(repo)
    now = repo.load(b.id).file_map()["notes.txt"].hash  # "two": still in the folder as hashed
    if repo.store.has(now):
        os.remove(repo.store.path(now))
    res = verify(repo)
    assert res["problems"] == [] and res["folder_only_files"] >= 1


def test_a_damaged_version_record(repo):
    a, b = two_versions(repo)
    with open(os.path.join(repo.dir, "snapshots", b.id + ".json"), "w") as f:
        f.write("{ not json")
    repo._headers.clear()  # (as a new command would read it)
    res = verify(repo)
    assert kinds(res) == ["version"] and res["problems"][0]["id"] == b.id
    assert res["in_history"] == 0 and res["other_versions"] == 2  # (it can't be read past it)


def test_the_version_the_project_is_on_missing(repo):
    a, b = two_versions(repo)
    os.remove(os.path.join(repo.dir, "snapshots", b.id + ".json"))
    res = verify(repo)
    assert kinds(res) == ["branch", "version"]  # (main's latest is that version too)
    assert next(p for p in res["problems"] if p["kind"] == "version")["detail"] == "the version the project is on is missing"


def test_a_missing_folder_list(repo):
    a, b = two_versions(repo)
    m = repo.read_record(b.id)
    os.remove(repo.tree_path(m.tree))
    repo._trees.clear()  # (as a new command would read it)
    res = verify(repo)
    assert any(p["kind"] == "folder_list" and p["id"] == b.id for p in res["problems"])


def test_a_branch_whose_latest_version_is_missing(repo):
    two_versions(repo)
    repo.set_branch_head("ghost", "ab" * 32)
    res = verify(repo)
    assert [(p["kind"], p["path"]) for p in res["problems"]] == [("branch", "ghost")]
