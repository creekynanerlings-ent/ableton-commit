# A commit waits until Live has finished writing the project's sets: a set
# half-written can't be read, and a synced folder can land a save seconds late.
import os
import threading
import time

import pytest

from dawcommit.project import Repo, settle
from dawcommit.project.commit import CommitMixin, SetsStillChanging


def _old(path: str) -> None:
    t = time.time() - 60
    os.utime(path, (t, t))


def _rewrite_every(path: str, every: float, until: threading.Event, start: bytes | None = None) -> threading.Thread:
    data = start if start is not None else open(path, "rb").read()

    def go():
        n = 0
        while not until.is_set():
            n += 1
            with open(path, "wb") as f:
                f.write(data + b"\0" * n)  # (a different size each time)
            time.sleep(every)

    t = threading.Thread(target=go, daemon=True)
    t.start()
    return t


def test_sets_left_alone_dont_wait(tmp_path):
    (tmp_path / "Song.als").write_bytes(b"x")
    _old(str(tmp_path / "Song.als"))
    t0 = time.monotonic()
    assert settle.wait_still(str(tmp_path), quiet=2, timeout=5)
    assert time.monotonic() - t0 < 0.5


def test_waits_while_a_set_changes(tmp_path):
    song = tmp_path / "Song.als"
    song.write_bytes(b"x")
    stop = threading.Event()
    _rewrite_every(str(song), 0.1, stop)
    threading.Timer(0.8, stop.set).start()
    t0 = time.monotonic()
    assert settle.wait_still(str(tmp_path), quiet=0.4, timeout=10, tick=0.05)
    assert time.monotonic() - t0 >= 0.8 + 0.3  # (until the writes stopped, and quiet after them)


def test_gives_up_when_it_never_stops(tmp_path, monkeypatch):
    # A set that changes every time it's looked at. (Faked: a thread rewriting
    # a real file can stall for longer than `quiet` on a busy Windows runner,
    # where every write is also scanned, and the wait then sees it as still.)
    looks = iter(range(1_000_000))
    monkeypatch.setattr(settle, "stamps", lambda root: [("Song.als", time.time_ns(), next(looks))])
    t0 = time.monotonic()
    assert not settle.wait_still(str(tmp_path), quiet=0.5, timeout=1, tick=0.05)
    assert 1 <= time.monotonic() - t0 < 3  # (gave up at the timeout)


def test_backups_and_history_dont_count(tmp_path):
    for sub in ("Backup", ".r3v"):
        (tmp_path / sub).mkdir()
        (tmp_path / sub / "Song [2026].als").write_bytes(b"x")
    (tmp_path / "Ideas").mkdir()
    (tmp_path / "Ideas" / "Alt.als").write_bytes(b"y")
    assert [os.path.relpath(p, tmp_path) for p, _, _ in settle.stamps(str(tmp_path))] == [os.path.join("Ideas", "Alt.als")]


def test_watch_waits_even_for_old_sets_and_stop_ends_it(tmp_path):
    (tmp_path / "Song.als").write_bytes(b"x")
    _old(str(tmp_path / "Song.als"))
    t0 = time.monotonic()
    assert settle.wait_still(str(tmp_path), quiet=0.3, timeout=5, tick=0.05, watch=True)
    assert time.monotonic() - t0 >= 0.3
    stop = threading.Event()
    stop.set()
    t0 = time.monotonic()
    assert settle.wait_still(str(tmp_path), quiet=5, timeout=10, tick=0.05, stop=stop, watch=True)
    assert time.monotonic() - t0 < 0.5


@pytest.fixture
def repo(new_project, monkeypatch):
    monkeypatch.setenv("R3V_AUTHOR", "yi")
    root = new_project()
    r = Repo.init(root)
    r.snapshot("first")
    return r


def test_a_commit_waits_for_lives_save(repo, monkeypatch):
    monkeypatch.setattr(CommitMixin, "SETTLE_QUIET", 0.4)
    song = os.path.join(repo.root, "Song.als")
    whole = open(song, "rb").read()
    stop = threading.Event()
    _rewrite_every(song, 0.1, stop, start=whole[: len(whole) // 2])  # Live writing: half a set
    def finish():
        stop.set()
        time.sleep(0.15)
        with open(song, "wb") as f:  # then the whole set, changed
            f.write(whole)
        os.utime(song)
    threading.Timer(0.8, finish).start()
    with open(os.path.join(repo.root, "notes.txt"), "w") as f:
        f.write("a change")
    m = repo.snapshot("while Live saved")  # (a half set would fail to read)
    assert m.message == "while Live saved"


def test_a_commit_gives_up_if_live_never_finishes(repo, monkeypatch):
    monkeypatch.setattr(CommitMixin, "SETTLE_QUIET", 0.4)
    monkeypatch.setattr(CommitMixin, "SETTLE_TIMEOUT", 1.0)
    song = os.path.join(repo.root, "Song.als")
    head = repo.head()
    stop = threading.Event()
    _rewrite_every(song, 0.05, stop)
    try:
        with pytest.raises(SetsStillChanging) as e:
            repo.snapshot("never")
        assert e.value.code == "project_busy"
    finally:
        stop.set()
    assert repo.head() == head  # no version saved
