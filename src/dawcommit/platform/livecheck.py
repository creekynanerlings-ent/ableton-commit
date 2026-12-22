"""Detects a set open in Ableton Live, which keeps its own copy in memory and
would overwrite files changed on disk.

Ported from R3V internal/livecheck. Window titles name the open set: on
Windows they come from EnumWindows (as R3V); on macOS from System Events,
which needs Accessibility permission for the terminal or app asking. When
Live runs and its windows can't be read, the answer is "?" (better to ask
once too often), as R3V answers everywhere outside Windows.
"""

from __future__ import annotations

import glob
import os
import subprocess
import sys

import psutil


def is_live(exe: str) -> bool:
    """Whether a process name or executable path is Ableton Live's."""
    return "ableton live" in exe.lower()


def live_pids() -> list[int]:
    """The ids of the Live processes running."""
    pids = []
    for p in psutil.process_iter(["name", "exe"]):
        try:
            names = [p.info.get("name") or "", p.info.get("exe") or ""]
        except (psutil.Error, OSError):  # pragma: no cover - a process gone meanwhile
            continue
        if any(is_live(n) for n in names):
            pids.append(p.pid)
    return pids


def running() -> bool:
    """Whether an Ableton Live process appears to be running (False when
    that can't be told)."""
    try:
        return bool(live_pids())
    except (psutil.Error, OSError):  # pragma: no cover
        return False


def set_name(title: str) -> str:
    """The set's name in a Live window title: "Song - Ableton Live 12 Suite",
    "Song* - Ableton Live 12 Suite" (unsaved) or "Song [Song Project] -
    Ableton Live 11 Suite" on Windows; just "Song" (or "Song*") on macOS,
    where Live 12 leaves its name out. Other windows of Live (plug-ins,
    Preferences) give their own titles; they only count when a set of the
    project has that name, so better one warning too many than one missing."""
    i = title.rfind(" - Ableton Live")
    name = (title[:i] if i >= 0 else title).strip()
    j = name.rfind(" [")
    if j > 0 and name.endswith("]"):
        name = name[:j]
    return name.removesuffix("*").strip()


class Unsupported(Exception):
    """The window titles can't be read here (another system, or no permission)."""
    pass


def _titles_windows(pids: list[int]) -> list[str]:  # pragma: no cover - Windows only
    """The titles of the windows of some processes, on Windows.

    Args:
        pids: The process ids.

    Returns:
        The titles of their visible windows.

    Raises:
        Unsupported: Not on Windows.
    """
    if sys.platform != "win32":  # (and to the type checker: the rest is Windows')
        raise Unsupported("window titles: Windows only here")
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    want = set(pids)
    titles: list[str] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in want and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(512)
            if user32.GetWindowTextW(hwnd, buf, 512) > 0:
                titles.append(buf.value)
        return True

    user32.EnumWindows(proc(cb), 0)
    return titles


_OSASCRIPT = ('tell application "System Events" to get name of every window of '
              '(every process whose unix id is {pid})')


def _titles_macos(pids: list[int]) -> list[str]:
    """The titles of the windows of some processes, on a Mac (through System Events).

    Args:
        pids: The process ids.

    Returns:
        The titles.

    Raises:
        Unsupported: osascript failed (Live has no Accessibility permission, say).
    """
    titles: list[str] = []
    for pid in pids:
        try:
            out = subprocess.run(["osascript", "-e", _OSASCRIPT.format(pid=pid)], capture_output=True,
                                 text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            raise Unsupported() from None
        if out.returncode != 0:  # no Accessibility permission, say
            raise Unsupported()
        # A list of lists, comma separated: "Song - Ableton Live 12 Suite, ..."
        titles += [t.strip() for t in out.stdout.strip().split(", ") if t.strip()]
    return titles


def window_titles(pids: list[int]) -> list[str]:
    """The titles of Live's windows; Unsupported when they can't be read."""
    if sys.platform == "win32":  # pragma: no cover
        return _titles_windows(pids)
    if sys.platform == "darwin":
        return _titles_macos(pids)
    raise Unsupported()


def shows(name: str) -> bool:
    """Whether a Live window shows the set called name (False when it can't
    be told)."""
    try:
        pids = live_pids()
        titles = window_titles(pids) if pids else []
    except (psutil.Error, OSError, Unsupported):  # pragma: no cover
        return False
    return any(set_name(t).lower() == name.lower() for t in titles)


def open_set(root: str) -> str:
    """The name of a set of the project in root that is open in Live, or "".
    Live's window title only shows the set's name, so a set of another
    project with the same name counts too. "?" when Live runs but the open
    set can't be told."""
    try:
        pids = live_pids()
    except (psutil.Error, OSError):  # pragma: no cover
        return ""
    if not pids:
        return ""
    try:
        titles = window_titles(pids)
    except Unsupported:
        return "?"
    sets = glob.glob(os.path.join(glob.escape(root), "*.als"))
    for t in titles:
        name = set_name(t)
        if not name:
            continue
        for s in sets:
            if os.path.splitext(os.path.basename(s))[0].lower() == name.lower():
                return os.path.basename(s)
    return ""
