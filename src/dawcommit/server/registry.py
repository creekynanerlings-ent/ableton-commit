"""The projects the app lists: folders on this computer, kept in the user's
settings (macOS: ~/Library/Application Support/DAW Commit; Windows:
%APPDATA%\\DAW Commit; DCM_CONFIG_DIR elsewhere or for tests)."""

from __future__ import annotations

import json
import os
import sys

from ..store.store import write_atomic

FILE = "projects.json"


def config_dir() -> str:
    """The folder for the app's settings: DCM_CONFIG_DIR, else the system's place.

    Returns:
        ``%APPDATA%/DAW Commit`` on Windows, ``~/Library/Application Support/DAW
        Commit`` on a Mac, ``$XDG_CONFIG_HOME/daw-commit`` elsewhere.
    """
    d = os.environ.get("DCM_CONFIG_DIR")
    if d:
        return d
    if sys.platform == "win32":
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "DAW Commit")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/DAW Commit")
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "daw-commit")


def _path() -> str:
    """The path of the list of projects."""
    return os.path.join(config_dir(), FILE)


def listed_paths() -> list[str]:
    """The project folders on the app's list ([] when there's no list or it can't be read)."""
    try:
        with open(_path(), "rb") as f:
            data = json.loads(f.read())
    except (OSError, ValueError):
        return []
    return [p for p in data.get("projects", []) if isinstance(p, str)]


def listed() -> list[dict]:
    """Each listed project: its folder, name, and whether it's still there."""
    out = []
    for p in listed_paths():
        name = os.path.basename(p).removesuffix(" Project")
        try:
            with open(os.path.join(p, ".r3v", "config.json"), "rb") as f:
                name = json.loads(f.read()).get("name") or name
            here = True
        except (OSError, ValueError):
            here = False
        out.append({"path": p, "name": name, "missing": not here})
    return out


def _save(paths: list[str]) -> None:
    """Writes the list of project folders (atomically)."""
    os.makedirs(config_dir(), exist_ok=True)
    write_atomic(_path(), (json.dumps({"projects": paths}, indent=2, ensure_ascii=False) + "\n").encode())


def add(path: str) -> None:
    """Adds a project folder to the app's list (once)."""
    path = os.path.abspath(path)
    paths = listed_paths()
    if path not in paths:
        _save(paths + [path])


def remove(path: str) -> None:
    """Takes a project folder off the app's list."""
    path = os.path.abspath(path)
    _save([p for p in listed_paths() if p != path])
