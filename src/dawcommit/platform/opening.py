"""Opening a file or folder the way the system would, or with a given app."""

from __future__ import annotations

import os
import subprocess
import sys

# Folders macOS treats as one item (a package): opening one runs it, or
# installs it, instead of showing what's inside.
PACKAGE_SUFFIXES = (
    ".app", ".bundle", ".framework", ".plugin", ".component", ".vst", ".vst3", ".kext", ".prefpane",
    ".saver", ".appex", ".mpkg", ".pkg", ".workflow", ".action", ".qlgenerator", ".mdimporter",
)


def is_package(path: str) -> bool:
    """Whether path names a folder macOS opens as one item (an app, a plug-in, an installer).

    Args:
        path: The folder.

    Returns:
        True when its name ends in a package suffix (case ignored).
    """
    return os.path.basename(os.path.normpath(path)).lower().endswith(PACKAGE_SUFFIXES)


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


def show_folder(path: str) -> None:  # pragma: no cover - opens a window
    """Shows a folder's contents in Finder or Explorer, never running anything.

    Args:
        path: The folder.

    Raises:
        ValueError: path is a package (see is_package), which opening would run.
    """
    if is_package(path):
        raise ValueError(f"{path} is an app or package, not a folder to show")
    if sys.platform == "darwin":
        subprocess.Popen(["open", path])
    elif sys.platform == "win32":
        subprocess.Popen(["explorer.exe", path], close_fds=True)
    else:
        subprocess.Popen(["xdg-open", path])
