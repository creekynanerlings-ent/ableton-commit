# The platform layer: file locks, and telling a set open in Live. The OS
# calls are stubbed so both systems' logic runs everywhere; a few tests use
# the real calls on their own system.
import subprocess
import sys
import threading
import time

import pytest

from abletoncommit.platform import flock, livecheck


def test_lock_excludes_and_releases(tmp_path):
    p = str(tmp_path / "lock")
    unlock = flock.lock(p)
    # Another holder (a thread here: flock locks are per open file) waits.
    t0 = time.monotonic()
    with pytest.raises(flock.BusyError):
        flock.lock(p, wait=0.2)
    assert time.monotonic() - t0 >= 0.15
    threading.Timer(0.1, unlock).start()
    again = flock.lock(p, wait=2)
    again()
    again()  # releasing twice is harmless


def test_lock_no_access(tmp_path, monkeypatch):
    def denied(*a, **k):
        raise PermissionError("no")

    monkeypatch.setattr(flock.os, "open", denied)
    with pytest.raises(flock.NoAccessError):
        flock.lock(str(tmp_path / "lock"))


@pytest.mark.parametrize("title,want", [
    ("Song - Ableton Live 12 Suite", "Song"),
    ("Song* - Ableton Live 12 Suite", "Song"),
    ("Song [Song Project] - Ableton Live 11 Suite", "Song"),
    ("My - Song - Ableton Live 12 Lite", "My - Song"),
    (" - Ableton Live 12", ""),
    # macOS: Live 12 titles its window with the set's name alone
    ("Test Song", "Test Song"),
    ("Test Song*", "Test Song"),
    ("Song [Song Project]", "Song"),
])
def test_set_name(title, want):
    assert livecheck.set_name(title) == want


def test_is_live():
    assert livecheck.is_live("/Applications/Ableton Live 12 Suite.app/Contents/MacOS/Live")
    assert livecheck.is_live("Ableton Live 12 Suite.exe") and not livecheck.is_live("Finder")


def _project(tmp_path):
    (tmp_path / "Song.als").write_bytes(b"x")
    (tmp_path / "Other.als").write_bytes(b"x")
    return str(tmp_path)


def test_open_set_not_running(tmp_path, monkeypatch):
    monkeypatch.setattr(livecheck, "_live_pids", lambda: [])
    assert livecheck.open_set(_project(tmp_path)) == ""


def test_open_set_from_titles(tmp_path, monkeypatch):
    monkeypatch.setattr(livecheck, "_live_pids", lambda: [42])
    monkeypatch.setattr(livecheck, "window_titles", lambda pids: ["song* - Ableton Live 12 Suite", "Browser"])
    assert livecheck.open_set(_project(tmp_path)) == "Song.als"
    monkeypatch.setattr(livecheck, "window_titles", lambda pids: ["Elsewhere - Ableton Live 12 Suite"])
    assert livecheck.open_set(_project(tmp_path)) == ""


def test_open_set_macos_titles(tmp_path, monkeypatch):
    """Live 12 on macOS: the window is titled with the set's name alone, and
    a plug-in's window is another window of Live."""
    monkeypatch.setattr(livecheck, "_live_pids", lambda: [42])
    monkeypatch.setattr(livecheck, "window_titles", lambda pids: ["Ableton Commit/Main", "Song*"])
    assert livecheck.open_set(_project(tmp_path)) == "Song.als"
    monkeypatch.setattr(livecheck, "window_titles", lambda pids: ["Ableton Commit/Main", "Elsewhere"])
    assert livecheck.open_set(_project(tmp_path)) == ""


def test_open_set_unknown_when_titles_cant_be_read(tmp_path, monkeypatch):
    """Live runs, its windows can't be read (macOS without Accessibility):
    "?", better to ask once too often."""
    monkeypatch.setattr(livecheck, "_live_pids", lambda: [42])

    def no(pids):
        raise livecheck.Unsupported()

    monkeypatch.setattr(livecheck, "window_titles", no)
    assert livecheck.open_set(_project(tmp_path)) == "?"


def test_macos_titles_parsed(monkeypatch):
    def run(cmd, **kw):
        assert cmd[0] == "osascript" and "unix id is 7" in cmd[2]
        return subprocess.CompletedProcess(cmd, 0, "Song - Ableton Live 12 Suite, Mixer\n", "")

    monkeypatch.setattr(livecheck.subprocess, "run", run)
    assert livecheck._titles_macos([7]) == ["Song - Ableton Live 12 Suite", "Mixer"]


def test_macos_titles_denied(monkeypatch):
    monkeypatch.setattr(livecheck.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "not allowed assistive access"))
    with pytest.raises(livecheck.Unsupported):
        livecheck._titles_macos([7])


def test_other_systems_unsupported(monkeypatch):
    monkeypatch.setattr(livecheck.sys, "platform", "linux")
    with pytest.raises(livecheck.Unsupported):
        livecheck.window_titles([1])


def test_running_real():
    assert livecheck.running() in (True, False)  # (the real process list)


@pytest.mark.windows
@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_titles_real():  # pragma: no cover
    assert isinstance(livecheck._titles_windows([0]), list)
