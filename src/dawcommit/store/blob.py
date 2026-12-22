"""How file contents are kept in storage: as they are, or compressed (zstd)
when that saves enough. A file is still known by the SHA-256 of its own
contents; only the bytes in storage differ.

A compressed blob starts with MAGIC, then a mode byte ('z' zstd, 's' as is,
'c' a chunk list: the file is kept as pieces, see chunk) and the data.
Anything else is the contents as they are (all blobs from before
compression). A file whose own contents start with MAGIC is stored behind the
header ('s'), so it is never taken for a compressed one.

Ported from R3V internal/blob/blob.go.
"""

from __future__ import annotations

import hashlib
import io
import os
import tempfile
from dataclasses import dataclass
from typing import Any, BinaryIO, cast

import zstandard

MAGIC = b"\xffR3V\x01"

MODE_ZSTD = ord("z")
MODE_STORED = ord("s")
MODE_CHUNKS = ord("c")

# Compressed blobs are kept only when at least this much smaller.
MIN_SAVING = 0.10

# How much of a file is tried first: a file that doesn't compress there is
# sent as it is without compressing the rest.
SAMPLE_SIZE = 1 << 20

# zstd level 3 is what Go's zstd SpeedDefault matches. The compressed bytes
# needn't match R3V's: a blob is known by its contents' hash, and either side
# decodes the other's frames.
LEVEL = 3

# Kinds of files that are compressed already.
INCOMPRESSIBLE = frozenset(
    {
        ".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".avif",
        ".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi",
        ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac",
        ".zip", ".7z", ".rar", ".gz", ".xz", ".zst", ".bz2",
        ".als",  # Live's sets are gzip
        ".docx", ".xlsx", ".pptx", ".jar", ".apk", ".unitypackage",
    }
)


class NewerFormatError(Exception):
    """The blob was made by a newer R3V."""

    def __init__(self, detail: str = "") -> None:
        msg = "stored by a newer R3V: update R3V to read it"
        super().__init__(f"{detail}: {msg}" if detail else msg)


class ChunkListError(Exception):
    """The blob is a chunk list, not contents (see open_blob)."""

    def __init__(self) -> None:
        super().__init__("blob: a chunk list")


@dataclass
class Encoded:
    """A file made ready for storage."""

    path: str  # the bytes to upload: a temporary file, or the file itself
    size: int
    sha256: str  # of the bytes to upload (hex)
    temp: bool = False  # path is temporary: remove() it when done
    encoded: bool = False  # has the header (compressed or stored behind it)

    def remove(self) -> None:
        """Removes the temporary file, when there is one."""
        if self.temp:
            try:
                os.remove(self.path)
            except FileNotFoundError:
                pass


def encode(path: str, hash: str, tmp_dir: str) -> Encoded:
    """Prepares the file at path (whose contents hash to hash) for storage,
    compressing it into a temporary file in tmp_dir when that saves at least
    MIN_SAVING. Otherwise the file goes as it is (no temporary file), unless
    its contents start with MAGIC."""
    size = os.stat(path).st_size
    as_is = Encoded(path=path, size=size, sha256=hash)
    with open(path, "rb") as f:
        head = f.read(len(MAGIC))
    # A file that happens to start with MAGIC can't be stored as it is: reading it
    # back, its first bytes would be taken for a header.
    starts_with_magic = head == MAGIC
    ext = os.path.splitext(path)[1].lower()
    # small, already compressed (audio, archives), or its first MiB doesn't shrink
    if not starts_with_magic and (size < 512 or ext in INCOMPRESSIBLE or not _worth_trying(path)):
        return as_is
    enc = _write(path, tmp_dir, MODE_ZSTD)
    if enc.size <= size * (1 - MIN_SAVING):
        return enc
    enc.remove()
    if not starts_with_magic:
        return as_is
    return _write(path, tmp_dir, MODE_STORED)  # never taken for a compressed blob


def _worth_trying(path: str) -> bool:
    """Compresses the start of the file: does it shrink?"""
    try:
        with open(path, "rb") as f:
            sample = f.read(SAMPLE_SIZE)
    except OSError:
        return False
    if not sample:
        return False
    z = zstandard.ZstdCompressor(level=LEVEL).compress(sample)
    return len(z) <= len(sample) * (1 - MIN_SAVING)


def _write(path: str, tmp_dir: str, mode: int) -> Encoded:
    """Encodes the file with mode into a temporary file."""
    os.makedirs(tmp_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="blob-", dir=tmp_dir)
    ok = False
    try:
        h = hashlib.sha256()
        with os.fdopen(fd, "wb") as out, open(path, "rb") as src:
            w = _HashingWriter(out, h)
            w.write(MAGIC + bytes([mode]))
            if mode == MODE_ZSTD:
                cctx = zstandard.ZstdCompressor(level=LEVEL)
                with cctx.stream_writer(w, closefd=False) as zw:
                    _copy(src, zw)
            else:
                _copy(src, w)
        ok = True
        return Encoded(path=tmp, size=w.n, sha256=h.hexdigest(), temp=True, encoded=True)
    finally:
        if not ok:
            try:
                os.remove(tmp)
            except FileNotFoundError:
                pass


class _HashingWriter(io.RawIOBase):
    """Writes through to f, hashing and counting what goes by."""

    def __init__(self, f: BinaryIO, h) -> None:
        self.f, self.h, self.n = f, h, 0

    def writable(self) -> bool:
        """True: it's a writer."""
        return True

    def write(self, b) -> int:
        """Writes bytes through, hashing and counting them.

        Args:
            b: The bytes.

        Returns:
            How many were written (all of them).
        """
        self.f.write(b)
        self.h.update(b)
        self.n += len(b)
        return len(b)


def _copy(src: BinaryIO, dst, bufsize: int = 1 << 20) -> None:
    """Copies a file object to another in pieces.

    Args:
        src: Where to read.
        dst: Where to write.
        bufsize: How much to copy at a time.
    """
    while chunk := src.read(bufsize):
        dst.write(chunk)


def new_reader(r: BinaryIO) -> BinaryIO:
    """Reads a blob from storage as the file's own contents: decoded when it
    has the header, as it is otherwise. A chunk list is ChunkListError."""
    rc, is_list = open_blob(r)
    if is_list:
        rc.close()
        raise ChunkListError()
    return rc


def open_blob(r: BinaryIO) -> tuple[BinaryIO, bool]:
    """Reads a blob from storage: the file's own contents, or (is_list) the
    text of a chunk list."""
    # peek: the header is looked at without reading past it
    br = r if hasattr(r, "peek") else io.BufferedReader(cast(Any, r), 64 << 10)  # (r: any binary stream)
    head = br.peek(len(MAGIC) + 1)[: len(MAGIC) + 1]
    if len(head) < len(MAGIC) + 1 or head[: len(MAGIC)] != MAGIC:  # no header: the file as it is
        return br, False
    mode = head[len(MAGIC)]
    br.read(len(MAGIC) + 1)  # skip the header
    if mode == MODE_STORED:
        return br, False
    if mode in (MODE_ZSTD, MODE_CHUNKS):
        dec = zstandard.ZstdDecompressor().stream_reader(br, read_across_frames=True)
        return io.BufferedReader(dec), mode == MODE_CHUNKS
    raise NewerFormatError(f"blob: unknown mode {chr(mode)!r}")  # a mode a newer R3V added


def is_chunk_list(head: bytes) -> bool:
    """Tells from a blob's first bytes whether it is a chunk list."""
    return len(head) > len(MAGIC) and head[: len(MAGIC)] == MAGIC and head[len(MAGIC)] == MODE_CHUNKS


def encode_bytes(data: bytes) -> bytes:
    """Data ready for storage (a piece of a file): compressed when that saves
    at least MIN_SAVING, as it is otherwise (behind the header when it starts
    with MAGIC)."""
    if len(data) >= 512:
        z = MAGIC + bytes([MODE_ZSTD]) + zstandard.ZstdCompressor(level=LEVEL).compress(data)
        if len(z) <= len(data) * (1 - MIN_SAVING):
            return z
    if data.startswith(MAGIC):
        return MAGIC + bytes([MODE_STORED]) + data
    return data


def _zstd_decode(b: bytes) -> bytes:
    """The decompressed content of zstd data (one frame or several, with or without a content size)."""
    # decompressobj handles frames with or without a content size, and
    # several frames one after another.
    out = []
    while b:
        d = zstandard.ZstdDecompressor().decompressobj()
        out.append(d.decompress(b))
        b = d.unused_data
    return b"".join(out)


def decode_bytes(b: bytes) -> bytes:
    """The contents of a blob read whole (a piece of a file)."""
    if len(b) < len(MAGIC) + 1 or b[: len(MAGIC)] != MAGIC:
        return b
    mode = b[len(MAGIC)]
    if mode == MODE_STORED:
        return b[len(MAGIC) + 1 :]
    if mode == MODE_ZSTD:
        return _zstd_decode(b[len(MAGIC) + 1 :])
    if mode == MODE_CHUNKS:
        raise ChunkListError()
    raise NewerFormatError(f"blob: unknown mode {chr(mode)!r}")


def chunk_list(text: bytes) -> bytes:
    """The blob that keeps a file as pieces: text from chunk.List.encode."""
    return MAGIC + bytes([MODE_CHUNKS]) + zstandard.ZstdCompressor(level=LEVEL).compress(text)


def read_chunk_list(b: bytes) -> bytes:
    """The text of a chunk-list blob."""
    if not is_chunk_list(b):
        raise ValueError("blob: not a chunk list")
    return _zstd_decode(b[len(MAGIC) + 1 :])
