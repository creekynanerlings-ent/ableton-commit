"""A content-addressed blob store: objects are named by the SHA-256 of their
bytes and sharded into <dir>/<first two hex>/<rest>.

Ported from R3V internal/store (store.go, copy.go, replace.go).
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import tempfile
import time
from typing import BinaryIO

from .manifest import valid_hash

_BUF = 1 << 20


class ObjectNotFound(FileNotFoundError):
    """The store has no object with that hash."""
    pass


class Store:
    """A content-addressed store in a folder.

    Attributes:
        dir: The folder (``.r3v/objects``).
    """
    def __init__(self, dir: str) -> None:
        self.dir = dir

    @classmethod
    def open(cls, dir: str) -> Store:
        """A store in a folder, making its ``tmp`` folder if needed.

        Args:
            dir: The folder.

        Returns:
            The store.
        """
        os.makedirs(os.path.join(dir, "tmp"), exist_ok=True)
        return cls(dir)

    def path(self, hash: str) -> str:
        """Where an object lives on disk."""
        return os.path.join(self.dir, hash[:2], hash[2:])

    def has(self, hash: str) -> bool:
        """Whether the store has an object (False for a string that isn't a hash)."""
        return valid_hash(hash) and os.path.exists(self.path(hash))

    def put(self, r: BinaryIO) -> tuple[str, int]:
        """Streams r into the store; returns its hash and size. Storing an
        object that already exists is a no-op."""
        fd, tmp = tempfile.mkstemp(prefix="put-", dir=os.path.join(self.dir, "tmp"))
        try:
            h = hashlib.sha256()
            n = 0
            with os.fdopen(fd, "wb") as f:
                while b := r.read(_BUF):
                    f.write(b)
                    h.update(b)
                    n += len(b)
            hash = h.hexdigest()
            if self.has(hash):
                return hash, n
            dst = self.path(hash)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            try:
                replace(tmp, dst)
            except OSError:
                if not self.has(hash):
                    raise
            return hash, n
        finally:
            try:
                os.remove(tmp)  # gone after a successful replace
            except FileNotFoundError:
                pass

    def put_bytes(self, data: bytes) -> str:
        """Puts bytes in the store.

        Args:
            data: The content.

        Returns:
            Its hash.
        """
        import io

        return self.put(io.BytesIO(data))[0]

    def put_file(self, path: str) -> tuple[str, int]:
        """Stores the contents of a file."""
        with open(path, "rb") as f:
            return self.put(f)

    def open_object(self, hash: str) -> BinaryIO:
        """A reader for an object."""
        if not valid_hash(hash):
            raise ValueError(f"store: invalid hash {hash!r}")
        try:
            return open(self.path(hash), "rb")
        except FileNotFoundError:
            raise ObjectNotFound(f"store: object {hash[:12]} not found") from None

    def read(self, hash: str) -> bytes:
        """An object's content.

        Args:
            hash: Its hash.

        Returns:
            The bytes.
        """
        with self.open_object(hash) as f:
            return f.read()

    def export(self, hash: str, dst: str) -> None:
        """Writes an object to dst atomically, creating parent folders."""
        with self.open_object(hash) as f:
            write_atomic(dst, f)

    def list(self) -> dict[str, int]:
        """Every object stored, by hash, with its size on disk."""
        out: dict[str, int] = {}
        for shard in os.scandir(self.dir):
            if not shard.is_dir() or len(shard.name) != 2:
                continue  # e.g. tmp
            for f in os.scandir(shard.path):
                h = shard.name + f.name
                if valid_hash(h):
                    try:
                        out[h] = f.stat().st_size
                    except OSError:
                        pass
        return out


def write_atomic(path: str, r: BinaryIO | bytes) -> None:
    """Writes r to path via a temp file in the same folder."""
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".r3v-", dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            if isinstance(r, (bytes, bytearray, memoryview)):
                f.write(r)
            else:
                shutil.copyfileobj(r, f, _BUF)
        replace(tmp, path)
    finally:
        try:
            os.remove(tmp)
        except FileNotFoundError:
            pass


def copy_atomic(src: str, path: str) -> None:
    """Writes a copy of the file src to path, as write_atomic does. Never a
    hard link: tools write files in place, and that would change both. The
    copy is a new file: written now, writable."""
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".r3v-", dir=folder)
    os.close(fd)
    try:
        shutil.copyfile(src, tmp)  # the system's copy (clones on APFS/ReFS where it can)
        # (a system copy may keep the source's time and read-only mark: a
        # build tool would take a file put in place now for an old one)
        os.chmod(tmp, 0o644)
        now = time.time()
        os.utime(tmp, (now, now))
        replace(tmp, path)
    finally:
        try:
            os.remove(tmp)
        except FileNotFoundError:
            pass


def hash_file(path: str) -> tuple[str, int]:
    """The SHA-256 of a file without storing it, and its size."""
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as f:
        while b := f.read(_BUF):
            h.update(b)
            n += len(b)
    return h.hexdigest(), n


# On Windows replacing or removing a file fails while it is read-only (as
# projects that came from Perforce are), or while another program holds it
# for a moment (virus scanners and search indexers open new files). replace
# and remove clear the read-only mark and try again for a couple of seconds.

RETRY_FOR = 2.0


def replace(src: str, dst: str) -> None:
    """Moves src over dst."""
    _retry(dst, lambda: os.replace(src, dst))


def remove(path: str) -> None:
    """Removes a file; one that isn't there is FileNotFoundError."""
    _retry(path, lambda: os.remove(path))


def _retry(path: str, op) -> None:
    """Runs a file operation, retrying while another program holds the file.

    A read-only file is made writable and tried again at once; other errors are
    retried with a growing wait for up to RETRY_FOR seconds (Windows: an
    antivirus or the indexer may have the file open).

    Args:
        path: The file the operation acts on.
        op: The operation.

    Raises:
        FileNotFoundError: The file isn't there.
        OSError: It still fails after RETRY_FOR seconds.
    """
    wait = 0.02
    deadline = time.monotonic() + RETRY_FOR
    while True:
        try:
            op()
            return
        except FileNotFoundError:
            raise
        except OSError:
            if time.monotonic() > deadline:
                raise
        try:
            st = os.lstat(path)
            if stat.S_ISREG(st.st_mode) and not st.st_mode & stat.S_IWUSR:
                os.chmod(path, stat.S_IMODE(st.st_mode) | stat.S_IWUSR)
                continue  # read-only: cleared, try again now
        except OSError:
            pass
        time.sleep(wait)
        wait = min(wait * 2, 0.4)
