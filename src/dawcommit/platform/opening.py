"""Opening a file or folder the way the system would, or with a given app."""

from __future__ import annotations

import os
import subprocess
import sys


def open_path(path: str, app: str = "") -> None:  # pragma: no cover - opens a window
    """Opens path with app (a macOS .app or a Windows .exe), or with whatever
    the system opens it with when app is ""."""
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-a", app, path] if app else ["open", path])
    elif sys.platform == "win32":
        if app:
            subprocess.Popen([app, path], close_fds=True)
        else:
            os.startfile(path)  # type: ignore[attr-defined,unused-ignore]  # Windows only
    else:
        subprocess.Popen(["xdg-open", path])
