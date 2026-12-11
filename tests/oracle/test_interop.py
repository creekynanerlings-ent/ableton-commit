# The Go original as an oracle: R3V reads what this port writes, and this
# port reads what R3V writes, in the same project folder.
import json
import os
import shutil
import subprocess

import pytest

from abletoncommit.cli import main as climain
from abletoncommit.platform import livecheck
from abletoncommit.project import Repo
from abletoncommit.project.index import Index

from ..conftest import LIVE, assert_clean, write

pytestmark = pytest.mark.oracle


@pytest.fixture
def r3v(r3v_binary, tmp_path, monkeypatch):
    env = dict(os.environ, R3V_CONFIG_DIR=str(tmp_path / "r3v-config"), R3V_AUTHOR="go-side")
    monkeypatch.setattr(livecheck, "open_set", lambda root: "")

    def run(root: str, *args: str) -> dict:
        p = subprocess.run([r3v_binary, *args, "--json"], cwd=root, env=env, capture_output=True, text=True, timeout=120)
        out = json.loads(p.stdout)
        assert out["ok"], out
        return out["result"]

    return run


def test_r3v_reads_this_ports_project(repo, r3v):
    shutil.copy(LIVE / "Split-A.als", os.path.join(repo.root, "Song.als"))
    write(repo.root, "Notes/lyrics.txt", "a\nb\n")
    a = repo.snapshot("First version")
    repo.create_branch("idea")
    write(repo.root, "Notes/lyrics.txt", "a\nB\n")
    b = repo.snapshot('Idea <with> "quotes" & more\n\nDetails.')
    log = r3v(repo.root, "log")
    assert [v["id"] for v in log["versions"]] == [b.id, a.id]
    assert log["versions"][0]["message"] == b.message and log["versions"][0]["made_on"] == "idea"
    v = r3v(repo.root, "verify")
    assert v["problems"] == [] and v["versions"] == 2
    st = r3v(repo.root, "status")
    assert st["version"] == b.id and st["branch"] == "idea"
    assert [c["path"] for c in st["changes"]] in ([], [".r3v.yaml"])  # (R3V writes the presets it found)


def test_this_port_reads_r3vs_commits(repo, r3v):
    repo.snapshot("python first")
    shutil.copy(LIVE / "Split-B.als", os.path.join(repo.root, "Song.als"))
    write(repo.root, "Samples/new.wav", os.urandom(1000))
    saved = r3v(repo.root, "commit", "-m", "go second")["saved"]
    r = Repo.open(repo.root)
    assert r.head() == saved["id"]
    log = r.log()
    assert [m.message for m in log] == ["go second", "python first"] and log[0].author == "go-side"
    m = r.load(saved["id"])
    assert "Samples/new.wav" in m.file_map() and all(r.store.has(f.hash) for f in m.files)
    assert_clean(r)  # and R3V's index.bin read: nothing hashed differently
    ix = Index.load(r.dir)
    assert ix.entries["Samples/new.wav"].hash == m.file_map()["Samples/new.wav"].hash
    # Then this port goes on from R3V's version.
    write(r.root, "after.txt", "x")
    c = r.snapshot("python third")
    assert c.parents == [saved["id"]]
    assert r3v(repo.root, "verify")["problems"] == []


def test_same_set_diff_as_r3v(repo, r3v):
    repo.snapshot("v2")
    shutil.copy(LIVE / "Split-A.als", os.path.join(repo.root, "Song.als"))
    theirs = {c["path"]: c for c in r3v(repo.root, "status")["changes"]}["Song.als"]
    ours = [c for c in repo.status() if c.path == "Song.als"][0]
    assert [l for l in ours.set_diff.render().split("\n") if l.strip()] == theirs["set_changes"]
    assert ours.set_diff.weight() == theirs["weight"]


def test_status_json_matches_r3vs_fields(repo, r3v, capsys):
    import io

    repo.snapshot("v2")
    write(repo.root, "new.txt", "x")
    theirs = r3v(repo.root, "status")
    out = io.StringIO()
    climain.main(["-C", repo.root, "status", "--json"], out, io.StringIO())
    ours = json.loads(out.getvalue())["result"]
    for k in ("project", "branch", "version", "on_older_version", "connected"):
        assert ours[k] == theirs[k], k
    assert [c for c in ours["changes"] if c["path"] == "new.txt"] == [c for c in theirs["changes"] if c["path"] == "new.txt"]
