"""The index: file stat -> content hash, so unchanged samples are not hashed
again, and so a file rewritten on checkout (sample relinking) still maps to
the version's object it came from.

Ported from R3V internal/project/worktree.go: the same .r3v/index.bin
(the magic line, then per entry the path, length first, size, time, object
size as varints and the hash as 32 bytes), so R3V and this read each
other's.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from ..store.store import write_atomic

INDEX_FILE = "index.bin"
MAGIC = b"R3V-INDEX-1\n"


@dataclass(frozen=True)
class Entry:
    size: int
    mtime: int  # nanoseconds
    hash: str
    # The size of the object hash names; it differs from size when the file
    # was rewritten on checkout (sample relinking). 0: the same.
    obj_size: int = 0

    def object_size(self) -> int:
        return self.obj_size or self.size


def _uvarint(n: int) -> bytes:
    out = bytearray()
    while n >= 0x80:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


def _varint(n: int) -> bytes:
    # Go's zig-zag encoding.
    return _uvarint((n << 1) ^ (n >> 63) if n < 0 else n << 1)


def _read_uvarint(b: bytes, i: int) -> tuple[int, int]:
    x = shift = 0
    while True:
        if i >= len(b) or shift > 63:
            raise ValueError("damaged index")
        c = b[i]
        i += 1
        x |= (c & 0x7F) << shift
        if c < 0x80:
            return x, i
        shift += 7


def _read_varint(b: bytes, i: int) -> tuple[int, int]:
    ux, i = _read_uvarint(b, i)
    x = ux >> 1
    if ux & 1:
        x = ~x
    return x, i


def encode(entries: dict[str, Entry]) -> bytes:
    out = bytearray(MAGIC)
    for rel, e in entries.items():
        try:
            raw = bytes.fromhex(e.hash)
        except ValueError:
            continue  # not a content hash: hashed again when needed
        if len(raw) != 32:
            continue
        p = rel.encode("utf-8", "surrogateescape")
        out += _uvarint(len(p)) + p + _varint(e.size) + _varint(e.mtime) + _varint(e.obj_size) + raw
    return bytes(out)


def decode(data: bytes) -> dict[str, Entry]:
    if not data.startswith(MAGIC):
        raise ValueError("damaged index")
    out: dict[str, Entry] = {}
    i = len(MAGIC)
    while i < len(data):
        n, i = _read_uvarint(data, i)
        if len(data) - i < n:
            raise ValueError("damaged index")
        rel = data[i : i + n].decode("utf-8", "surrogateescape")
        i += n
        size, i = _read_varint(data, i)
        mtime, i = _read_varint(data, i)
        obj_size, i = _read_varint(data, i)
        if len(data) - i < 32:
            raise ValueError("damaged index")
        out[rel] = Entry(size, mtime, data[i : i + 32].hex(), obj_size)
        i += 32
    return out


class Index:
    def __init__(self, path: str) -> None:
        self.path = path
        self.entries: dict[str, Entry] = {}
        self.dirty = False

    @classmethod
    def load(cls, dir: str) -> Index:
        ix = cls(os.path.join(dir, INDEX_FILE))
        try:
            with open(ix.path, "rb") as f:
                ix.entries = decode(f.read())
        except (OSError, ValueError):
            ix.entries = {}  # unreadable: everything is hashed again
        return ix

    def save(self) -> None:
        if not self.dirty:
            return
        write_atomic(self.path, encode(self.entries))
        self.dirty = False

    def record(self, abs: str, rel: str, hash: str, obj_size: int) -> None:
        """Associates the file's current stat with object hash (of obj_size
        bytes)."""
        st = os.stat(abs)
        self.entries[rel] = Entry(st.st_size, st.st_mtime_ns, hash, obj_size)
        self.dirty = True

    def forget(self, rel: str) -> None:
        if self.entries.pop(rel, None) is not None:
            self.dirty = True

    def cached(self, rel: str, size: int, mtime: int) -> tuple[str, int] | None:
        """The content hash (and object size) of a file whose size and time
        haven't changed since it was hashed."""
        e = self.entries.get(rel)
        if e is not None and e.size == size and e.mtime == mtime:
            return e.hash, e.object_size()
        return None
