"""Waiting until Live has finished writing a project's sets.

Live writes a set when it saves, and a synced folder (Google Drive, Dropbox)
can land that write seconds later. Reading a set half-written fails (it
isn't whole gzip yet), so a commit, and the plug-in's hand-off, first wait
until the project's sets have stayed the same for a moment.
"""

from __future__ import annotations

import os
import threading
import time

SKIP = {".r3v", "Backup"}  # (the history, and Live's own backups: not the project's sets)


def stamps(root: str) -> list[tuple[str, int, int]]:
    """The project's sets (``.als`` files, in subfolders too), with when they
    last changed and their size.

    Args:
        root: The project folder.

    Returns:
        (path, mtime in ns, size) per set, sorted by path.
    """
    out = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        for name in files:
            if not name.lower().endswith(".als"):
                continue
            p = os.path.join(folder, name)
            try:
                st = os.stat(p)
            except OSError:
                continue
            out.append((p, st.st_mtime_ns, st.st_size))
    out.sort()
    return out


def wait_still(root: str, quiet: float, timeout: float, tick: float = 0.1, stop: threading.Event | None = None,
               watch: bool = False) -> bool:
    """Waits until no set of the project has changed for ``quiet`` seconds.

    Args:
        root: The project folder.
        quiet: How long the sets must stay the same (0: don't wait).
        timeout: The longest to wait, in seconds.
        tick: How often to look.
        stop: Set to stop waiting early.
        watch: Watch for ``quiet`` seconds even when the sets were last
            written longer ago than that (the hand-off: Live may still be
            about to write the set it just closed). Without it, sets left
            alone for ``quiet`` seconds already count as still, so a commit
            of a project nobody is saving doesn't wait at all.

    Returns:
        True once they're still (or stop was set); False at the timeout.
    """
    if quiet <= 0:
        return True
    last = stamps(root)
    if not watch:
        newest = max((t for _, t, _ in last), default=0) / 1e9
        if time.time() - newest >= quiet:
            return True
    since = time.monotonic()
    deadline = since + timeout
    while time.monotonic() - since < quiet:
        if stop is not None and stop.is_set():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(tick)
        now = stamps(root)
        if now != last:
            last, since = now, time.monotonic()
    return True
