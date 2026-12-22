"""Backing up a version: just its set in vc-backups, or a project of its own
with every sample collected in."""

from __future__ import annotations

import os
import shutil

import pytest

from abletoncommit.als.als import LiveSet
from abletoncommit.project import R3VError, Repo
from abletoncommit.project.checkout import BACKUP_DIR

from ...conftest import LIVE, assert_clean
from .test_repo import _with_external_sample


def _sample_paths(path: str) -> list[str]:
    return [r.path for r in LiveSet.load(path).sample_refs() if r.path and not r.pack]


@pytest.fixture
def two(new_project, monkeypatch, tmp_path):
    monkeypatch.setenv("R3V_AUTHOR", "yi")
    root = new_project()
    ext = _with_external_sample(root, tmp_path)
    r = Repo.init(root)
    v1 = r.snapshot("with external")
    shutil.copy(LIVE / "Split-A.als", os.path.join(root, "Song.als"))
    v2 = r.snapshot("v2")
    return r, v1, v2, ext


def test_just_save_writes_the_set_in_vc_backups(two):
    r, v1, v2, ext = two
    m, files = r.backup_sets(v1.id[:8])
    assert m.id == v1.id
    (f,) = files
    assert os.path.dirname(f) == os.path.join(r.root, BACKUP_DIR)
    assert os.path.basename(f) == f"Song (main, {v1.id[:10]}, {v1.time[:10]}).als"
    paths = _sample_paths(f)
    assert paths and all(os.path.exists(p.replace("/", os.sep)) for p in paths), paths
    assert ext.replace(os.sep, "/") in paths
    # The project itself is untouched, and the folder isn't a change.
    assert_clean(r)
    # Again: a second file, not over the first.
    _, (g,) = r.backup_sets(v1.id)
    assert g != f and g.endswith(" 2.als") and os.path.exists(f)
    assert_clean(r)


def test_just_save_from_a_branch_name(two):
    r, v1, v2, _ = two
    r.create_branch("old idea", from_=v1.id, switch=False)
    m, (f,) = r.backup_sets("old idea")
    assert m.id == v1.id and "(old idea, " in os.path.basename(f)
    m, (f,) = r.backup_sets("main")
    assert m.id == v2.id


def test_just_save_a_sample_gone_comes_from_the_history(two):
    r, v1, _, ext = two
    os.remove(ext)
    _, (f,) = r.backup_sets(v1.id)
    cached = r.external_cache_path(v1.external[0]).replace(os.sep, "/")
    assert cached in _sample_paths(f)
    assert open(cached, "rb").read() == b"RIFF-kick"


def test_no_set_no_backup(repo):
    os.remove(os.path.join(repo.root, "Song.als"))
    m = repo.snapshot("no set")
    with pytest.raises(R3VError, match="no Live Set"):
        repo.backup_sets(m.id)


def test_collect_copies_samples_the_version_did_not_store(two, monkeypatch, tmp_path):
    """Collect All: a sample outside the project that the version didn't keep
    but is still on this computer is copied in too."""
    r, v1, _, ext = two
    real = r.load

    def without_external(id):
        m = real(id)
        m.external = []
        return m

    monkeypatch.setattr(r, "load", without_external)
    out = tmp_path / "copy"
    r.export(v1.id, str(out))
    assert (out / "Samples" / "Imported" / "kick.wav").read_bytes() == b"RIFF-kick"
    paths = _sample_paths(str(out / "Song.als"))
    assert all(p.startswith(str(out).replace(os.sep, "/") + "/") for p in paths), paths


def test_collect_twice_gets_a_second_folder(two):
    r, v1, _, _ = two
    m = r.load(v1.id)
    first = r.export_folder(m)
    assert os.path.basename(first) == r.export_name(m) and first.endswith(" Project")
    r.export(v1.id, first)
    second = r.export_folder(m)
    assert second != first and second.endswith(" 2 Project")
    r.export(v1.id, second)
    assert os.path.exists(os.path.join(second, "Song.als"))
