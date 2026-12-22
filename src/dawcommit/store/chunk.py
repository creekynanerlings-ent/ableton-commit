"""Cuts big files into pieces where their content says (content-defined
chunking: a gear hash, normalized as in FastCDC), so an edit changes a few
pieces and the rest are stored once. A file kept this way is stored as a List
of its pieces (see R3V docs/design/chunked-files.md).

The cutting is part of the format: the same bytes must give the same pieces
in every R3V, or nothing matches what is stored already.

Ported from R3V internal/chunk/chunk.go. The hash loop is vectorized with
numpy: h at byte i is sum(gear[b[j]] << (i-j)) for j from MIN to i, and only
the last 22 bytes reach the 22 bits the masks test, so each position's
masked hash is a sum of 22 shifted terms, exactly as the loop computes it.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import BinaryIO, Callable

import numpy as np

from ._gear import GEAR

# Files at least this big are kept as pieces.
MIN_FILE = 16 << 20

# Piece sizes: never cut before MIN, harder to cut before AVG, easier after,
# always at MAX.
MIN = 256 << 10
AVG = 1 << 20
MAX = 4 << 20

MASK_HARD = (1 << 22) - 1  # before AVG (2 bits more than log2(AVG))
MASK_EASY = (1 << 18) - 1  # after AVG (2 bits fewer)

_BITS = 22  # the widest mask: only the last 22 bytes reach it
_WINDOW = 256 << 10  # positions hashed per numpy pass

_gear = np.array(GEAR, dtype=np.uint64)


def _cut_scalar(b: bytes) -> int:
    """The Go loop as it is; the reference cut() is checked against."""
    n = len(b)
    if n <= MIN:
        return n
    n = min(n, MAX)
    h = 0
    for i in range(MIN, n):
        h = ((h << 1) + GEAR[b[i]]) & 0xFFFFFFFFFFFFFFFF  # a uint64, wrapping as in Go
        m = MASK_HARD if i < AVG else MASK_EASY
        if h & m == 0:  # the low bits all 0: cut here
            return i + 1
    return n


def cut(b) -> int:
    """Where the first piece of b ends; b holds MAX bytes, or all that is
    left of the file."""
    n = len(b)
    if n <= MIN:
        return n
    n = min(n, MAX)
    arr = np.frombuffer(b, dtype=np.uint8, count=n)  # the bytes as an array, without a copy
    start = MIN
    while start < n:
        end = min(start + _WINDOW, n)
        # Each position's hash depends on the 22 bytes up to it, so the window's
        # bytes start 21 early (but never before MIN, where the Go loop starts at 0).
        base = max(MIN, start - (_BITS - 1))
        g = _gear[arr[base:end]]  # each byte's gear value
        off = start - base
        width = end - start
        # h[p] is the sum, for k from 0 to 21, of the gear value of the byte k back,
        # shifted left k bits: the bits the masks test, as the loop has them (uint64
        # sums wrap, and only carry upward, so the low bits stay exact).
        h = np.zeros(width, dtype=np.uint64)
        for k in range(_BITS):
            lo = max(0, k - off)  # positions whose byte k back is before MIN add nothing
            if lo >= width:
                break
            h[lo:] += g[off + lo - k : off + width - k] << np.uint64(k)
        pos = np.arange(start, end)
        masks = np.where(pos < AVG, MASK_HARD, MASK_EASY).astype(np.uint64)  # harder to cut before AVG, easier after
        hits = np.flatnonzero((h & masks) == 0)  # positions where the loop would cut; the first one wins
        if hits.size:
            return start + int(hits[0]) + 1
        start = end
    return n


def cut_stream(r: BinaryIO, fn: Callable[[memoryview], None]) -> None:
    """Reads r to its end, calling fn with each piece in order. The view is
    only valid during the call."""
    buf = bytearray()
    eof = False
    while True:
        while not eof and len(buf) < MAX:  # keep MAX bytes at hand (or the rest of the file)
            data = r.read(MAX - len(buf))
            if not data:
                eof = True
            else:
                buf += data
        if not buf:
            return
        n = cut(buf)
        with memoryview(buf) as mv:
            fn(mv[:n])
        del buf[:n]


@dataclass(frozen=True)
class Piece:
    """One piece of a file: the SHA-256 of its bytes, and how many."""

    hash: str
    size: int


HEADER = "r3v-chunks 1 fastcdc-gear"
_HEX64 = re.compile(r"[0-9a-fA-F]{64}")


@dataclass
class List:
    """A file as its pieces, in order."""

    pieces: list[Piece] = field(default_factory=list)

    def size(self) -> int:
        """The file's size: the sum of its pieces' sizes."""
        return sum(p.size for p in self.pieces)

    def hashes(self) -> list[str]:
        """The pieces' hashes, each once."""
        return list(dict.fromkeys(p.hash for p in self.pieces))

    def encode(self) -> bytes:
        """The list as text: a header line (format, algorithm, sizes), then
        "<hash> <size>" for each piece."""
        lines = [f"{HEADER} {MIN} {AVG} {MAX}\n"]
        lines += [f"{p.hash} {p.size}\n" for p in self.pieces]
        return "".join(lines).encode()


def parse(data: bytes) -> List:
    """Reads a list written by List.encode (any piece sizes)."""
    lines = data.decode("utf-8", "replace").splitlines()
    if not lines or not lines[0].startswith("r3v-chunks 1 "):
        raise ValueError("not a chunk list (or one made by a newer R3V)")
    out = List()
    for line in lines[1:]:
        f = line.split()
        if len(f) != 2 or not _HEX64.fullmatch(f[0]):
            raise ValueError(f"chunk list: bad line {line!r}")
        try:
            n = int(f[1])
        except ValueError:
            raise ValueError(f"chunk list: bad line {line!r}") from None
        if n <= 0 or n > 1 << 30:
            raise ValueError(f"chunk list: bad line {line!r}")
        out.pieces.append(Piece(f[0], n))
    return out


def hash_of(b) -> str:
    """The SHA-256 of b, as hex."""
    return hashlib.sha256(b).hexdigest()


def list_file(path: str) -> tuple[List, str]:
    """Cuts the file at path into pieces; also the SHA-256 of all of it."""
    h = hashlib.sha256()
    out = List()

    def add(p: memoryview) -> None:
        h.update(p)
        out.pieces.append(Piece(hash_of(p), len(p)))

    with open(path, "rb") as f:
        cut_stream(f, add)
    return out, h.hexdigest()
