"""An exclusive lock on a file, held until released or the process ends:
fcntl.flock on macOS, msvcrt.locking on Windows.

Ported from R3V internal/flock (which uses the same system calls).
"""

from __future__ import annotations

import os
import sys
import time
from typing import Callable


class BusyError(Exception):
    """Another process holds the lock."""


class NoAccessError(PermissionError):
    """The lock file can't be written (a sandbox, a read-only folder)."""

    def __init__(self, path: str) -> None:
        super().__init__(f"no write access to {path}")
        self.path = path


if sys.platform == "win32":  # pragma: no cover - exercised on Windows CI
    import msvcrt

    def _try(fd: int) -> bool:
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False

    def _release(fd: int) -> None:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
else:
    import fcntl

    def _try(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False

    def _release(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


def lock(path: str, wait: float = 0.0) -> Callable[[], None]:
    """Takes the lock at path, waiting up to wait seconds for another holder;
    returns the function that lets it go. BusyError when still held."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    except PermissionError:
        raise NoAccessError(path) from None
    deadline = time.monotonic() + wait
    delay = 0.02
    while not _try(fd):
        if time.monotonic() >= deadline:
            os.close(fd)
            raise BusyError(path)
        time.sleep(delay)
        delay = min(delay * 2, 0.25)

    released = False

    def unlock() -> None:
        nonlocal released
        if not released:
            released = True
            _release(fd)
            os.close(fd)

    return unlock
