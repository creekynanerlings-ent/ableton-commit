"""The hand-off that rewrites a project while Live has its set open, with
Live's windows and the opener faked."""

from __future__ import annotations

import os
import threading
import time

import pytest

from abletoncommit.platform import livecheck
from abletoncommit.server import livehandoff
from abletoncommit.server.livehandoff import HandOffError, HandOffs


class FakeLive:
    """Which set Live shows; opening a set changes it (unless it 'cancels')."""

    def __init__(self, showing: str, cancels: bool = False) -> None:
        self.showing = showing
        self.cancels = cancels
        self.opened: list[str] = []
        self.placeholder_up = False

    def open_set(self, root: str) -> str:
        return self.showing

    def shows(self, name: str) -> bool:
        return self.placeholder_up and name == os.path.splitext(livehandoff.PLACEHOLDER)[0]

    def opener(self, path: str) -> None:
        self.opened.append(path)
        if path.endswith(livehandoff.PLACEHOLDER):
            if not self.cancels:
                self.showing = ""
                self.placeholder_up = True
        else:
            self.showing = path.rsplit("/", 1)[-1]


class FakeRun:
    def __init__(self, diff_files=None, ok=True) -> None:
        self.calls: list[list[str]] = []
        self.diff_files = diff_files or []
        self.ok = ok

    def __call__(self, argv: list[str]) -> tuple[int, dict]:
        self.calls.append(argv)
        if argv[2] == "diff":
            return 0, {"ok": True, "result": {"files": self.diff_files}}
        if self.ok:
            return 0, {"ok": True, "result": {"branch": "main"}}
        return 1, {"ok": False, "error": {"code": "unsaved_changes", "message": "commit first"}}


def _setup(tmp_path, monkeypatch, live: FakeLive, run: FakeRun, **kw) -> tuple[HandOffs, str]:
    (tmp_path / "Song.als").write_bytes(b"x")
    monkeypatch.setattr(livecheck, "open_set", live.open_set)
    monkeypatch.setattr(livecheck, "shows", live.shows)
    kw.setdefault("settle", 0.02)
    h = HandOffs(run, opener=live.opener, placeholder=lambda: "/cfg/Switching/" + livehandoff.PLACEHOLDER,
                 tick=0.01, **kw)
    return h, str(tmp_path)


def _wait(h: HandOffs, project: str, timeout: float = 3) -> livehandoff.Job:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        j = h.get(project)
        if j and j.state not in livehandoff.ACTIVE:
            return j
        time.sleep(0.01)
    raise AssertionError(f"still {h.get(project).state}")


def test_closes_runs_and_reopens(tmp_path, monkeypatch):
    live, run = FakeLive("Song.als"), FakeRun()
    h, root = _setup(tmp_path, monkeypatch, live, run)
    h.start(root, "switch", {"branch": "main"})
    j = _wait(h, root)
    assert j.state == "done" and j.public()["ok"]
    assert live.opened == ["/cfg/Switching/" + livehandoff.PLACEHOLDER, os.path.join(root, "Song.als")]
    assert ["-C", root, "switch", "main"] in run.calls
    # the action ran after Live let go of the set, not before
    assert run.calls.index(["-C", root, "switch", "main"]) > 0


def test_live_keeps_the_set_nothing_runs(tmp_path, monkeypatch):
    """Cancel in Live's save prompt: the set stays; stopping the hand-off
    leaves everything as it was."""
    live, run = FakeLive("Song.als", cancels=True), FakeRun()
    h, root = _setup(tmp_path, monkeypatch, live, run)
    h.start(root, "goto", {"ref": "abc"})
    time.sleep(0.05)
    assert h.get(root).state == "closing"
    assert h.stop(root)
    j = _wait(h, root)
    assert j.state == "cancelled" and "nothing changed" in j.message
    assert run.calls == []
    assert live.opened == ["/cfg/Switching/" + livehandoff.PLACEHOLDER]


def test_gives_up_after_the_timeout(tmp_path, monkeypatch):
    live, run = FakeLive("Song.als", cancels=True), FakeRun()
    h, root = _setup(tmp_path, monkeypatch, live, run, timeout=0.05)
    h.start(root, "switch", {"branch": "main"})
    assert _wait(h, root).state == "cancelled" and run.calls == []


def test_windows_unreadable_refuses(tmp_path, monkeypatch):
    live, run = FakeLive("?"), FakeRun()
    h, root = _setup(tmp_path, monkeypatch, live, run)
    h.start(root, "switch", {"branch": "main"})
    j = _wait(h, root)
    assert j.state == "failed" and "Accessibility" in j.message
    assert run.calls == [] and live.opened == []


def test_set_not_open_just_runs(tmp_path, monkeypatch):
    live, run = FakeLive(""), FakeRun()
    h, root = _setup(tmp_path, monkeypatch, live, run)
    h.start(root, "switch", {"branch": "main"})
    assert _wait(h, root).state == "done"
    assert live.opened == []


def test_puts_back_sets_live_only_resaved(tmp_path, monkeypatch):
    files = [{"path": "Song.als", "kind": "set", "status": "modified", "set_changes": ["(no changes)"]},
             {"path": "Other.als", "kind": "set", "status": "modified", "set_changes": ["tempo: 120 -> 124"]},
             {"path": "a.wav", "kind": "file", "status": "modified"}]
    live, run = FakeLive("Song.als"), FakeRun(diff_files=files)
    h, root = _setup(tmp_path, monkeypatch, live, run)
    h.start(root, "switch", {"branch": "main"})
    _wait(h, root)
    assert ["-C", root, "discard", "Song.als"] in run.calls  # only the one without a change of its own


def test_action_fails_still_reopens(tmp_path, monkeypatch):
    live, run = FakeLive("Song.als"), FakeRun(ok=False)
    h, root = _setup(tmp_path, monkeypatch, live, run)
    h.start(root, "merge", {"branch": "idea"})
    j = _wait(h, root)
    assert j.state == "failed" and j.message == "commit first"
    assert live.opened[-1] == os.path.join(root, "Song.als")


def test_one_at_a_time(tmp_path, monkeypatch):
    live, run = FakeLive("Song.als", cancels=True), FakeRun()
    h, root = _setup(tmp_path, monkeypatch, live, run)
    h.start(root, "switch", {"branch": "main"})
    with pytest.raises(HandOffError) as e:
        h.start(root, "switch", {"branch": "main"})
    assert e.value.code == "project_busy"
    h.stop(root)
    _wait(h, root)


def test_bad_requests():
    h = HandOffs(FakeRun())
    with pytest.raises(HandOffError):
        h.start("/p", "format-disk", {})
    with pytest.raises(HandOffError):
        h.start("/p", "switch", {})


def test_merge_carries_choices():
    argv = livehandoff.ACTIONS["merge"]({"branch": "idea", "message": "m", "strategy": "ours",
                                         "resolve": {"track:1": "theirs"}})
    assert argv == ["merge", "idea", "-m", "m", "--strategy", "ours", "--resolve", "track:1=theirs"]


def test_undo_carries_choices():
    argv = livehandoff.ACTIONS["undo"]({"ref": "abc123", "resolve": {"Song.als#track:1/Mixer": "theirs"}})
    assert argv == ["undo", "abc123", "--resolve", "Song.als#track:1/Mixer=theirs"]


def test_reopen_target(tmp_path):
    (tmp_path / "A.als").write_bytes(b"x")
    assert livehandoff.reopen_target(str(tmp_path), "A.als").endswith("A.als")
    assert livehandoff.reopen_target(str(tmp_path), "Gone.als").endswith("A.als")  # the only set
    (tmp_path / "B.als").write_bytes(b"x")
    assert livehandoff.reopen_target(str(tmp_path), "Gone.als") == ""  # which one? don't guess


def test_seen_hides_the_outcome(tmp_path, monkeypatch):
    live, run = FakeLive(""), FakeRun()
    h, root = _setup(tmp_path, monkeypatch, live, run)
    h.start(root, "switch", {"branch": "main"})
    _wait(h, root)
    h.seen(root)
    assert h.get(root).seen


class LateSaveLive(FakeLive):
    """Live's window stops showing the set before its save has landed (a
    synced folder): the save comes a moment later, then the placeholder."""

    def __init__(self, root) -> None:
        super().__init__("Song.als")
        self.root = root

    def opener(self, path: str) -> None:
        self.opened.append(path)
        if not path.endswith(livehandoff.PLACEHOLDER):
            self.showing = os.path.basename(path)
            return
        self.showing = ""

        def save() -> None:
            time.sleep(0.15)
            (self.root / "Song.als").write_bytes(b"saved by Live")
            time.sleep(0.1)
            (self.root / "Song.als").write_bytes(b"saved by Live, finished")
            self.placeholder_up = True

        threading.Thread(target=save, daemon=True).start()


def test_waits_for_live_to_finish_saving(tmp_path, monkeypatch):
    """Found in Live: a merge ran while Live's save of the closed set was
    still on its way and was written over 3 s later."""
    live = LateSaveLive(tmp_path)
    seen = []

    def run(argv):
        if argv[2] != "diff":
            seen.append((tmp_path / "Song.als").read_bytes())
        return 0, {"ok": True, "result": {"files": []}}

    h, root = _setup(tmp_path, monkeypatch, live, FakeRun(), settle=0.1)
    h.run = run
    h.start(root, "merge", {"branch": "idea"})
    assert _wait(h, root).state == "done"
    assert seen == [b"saved by Live, finished"]
