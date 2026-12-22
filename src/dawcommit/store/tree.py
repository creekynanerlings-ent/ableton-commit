"""Trees: a version's folders, one text object per folder.

Ported from R3V internal/manifest/tree.go.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .manifest import FileEntry, id_of, short, valid_hash


@dataclass(frozen=True)
class TreeEntry:
    """A file or a folder in a tree."""

    name: str
    dir: bool  # a folder: hash is its tree
    hash: str  # a file's content, or a folder's tree
    size: int = 0  # a file's size


def _go_key(s: str) -> bytes:
    """A string's sort key as Go sorts strings: by its UTF-8 bytes."""
    # Go sorts strings by their UTF-8 bytes.
    return s.encode("utf-8", "surrogateescape")


def encode_tree(entries: list[TreeEntry]) -> bytes:
    """A folder's entries, one line each, sorted by name:

    d <tree hash> <name>
    f <content hash> <size> <name>
    """
    lines = []
    for e in sorted(entries, key=lambda e: _go_key(e.name)):
        if e.dir:
            lines.append(f"d {e.hash} {e.name}\n")
        else:
            lines.append(f"f {e.hash} {e.size} {e.name}\n")
    return "".join(lines).encode()


def parse_tree(hash: str, data: bytes) -> list[TreeEntry]:
    """Reads a tree and checks it against its hash."""
    got = id_of(data)
    if got != hash:
        raise ValueError(f"tree {short(hash)}: content hash is {short(got)}")
    text = data.decode("utf-8", "surrogateescape")
    if text == "":
        return []
    if not text.endswith("\n"):
        raise ValueError(f"tree {short(hash)}: unterminated line")
    out = []
    for line in text[:-1].split("\n"):
        e = None
        if line.startswith("d "):
            parts = line.split(" ", 2)  # a name can have spaces: split only as far as it starts
            if len(parts) == 3:
                e = TreeEntry(name=parts[2], dir=True, hash=parts[1])
        elif line.startswith("f "):
            parts = line.split(" ", 3)
            if len(parts) == 4 and _is_size(parts[2]):
                e = TreeEntry(name=parts[3], dir=False, hash=parts[1], size=int(parts[2]))
        # a name is one path part: never empty, never with a /
        if e is None or e.name == "" or "/" in e.name or not valid_hash(e.hash):
            raise ValueError(f"tree {short(hash)}: bad line {line!r}")
        out.append(e)
    return out


def _is_size(s: str) -> bool:
    """Whether a string is a size Go's ``strconv.ParseInt`` takes: a non-negative 64-bit integer."""
    # strconv.ParseInt(s, 10, 64) and >= 0: an optional sign, then digits.
    body = s[1:] if s[:1] in "+-" else s
    if not body.isascii() or not body.isdigit():
        return False
    n = int(s)
    return 0 <= n < 1 << 63


def build_trees(files: list[FileEntry]) -> tuple[str, dict[str, bytes]]:
    """Turns files (slash-separated paths) into trees, one per folder. Returns
    the top tree's hash and every tree by hash."""

    class Folder:
        __slots__ = ("files", "dirs")

        def __init__(self) -> None:
            self.files: list[TreeEntry] = []
            self.dirs: dict[str, Folder] = {}

    top = Folder()
    for f in files:
        if "\n" in f.path or "\r" in f.path:
            raise ValueError(f"{f.path!r}: names with line breaks can't be kept in a version")
        parts = f.path.split("/")
        node = top
        for p in parts[:-1]:  # the folders on the way, made as needed
            node = node.dirs.setdefault(p, Folder())
        node.files.append(TreeEntry(name=parts[-1], dir=False, hash=f.hash, size=f.size))

    trees: dict[str, bytes] = {}

    # Writes the trees bottom up: a folder's tree names its subfolders' hashes.
    def write(n: Folder) -> str:
        entries = list(n.files)
        for name, sub in n.dirs.items():
            entries.append(TreeEntry(name=name, dir=True, hash=write(sub)))
        data = encode_tree(entries)
        h = id_of(data)
        trees[h] = data
        return h

    return write(top), trees


def flatten(
    root: str,
    get: Callable[[str], list[TreeEntry]],
    visit: Callable[[str], None] | None = None,
) -> list[FileEntry]:
    """The files under the tree root (sorted by path), reading trees with
    get. visit, when given, sees every tree hash once."""
    out: list[FileEntry] = []

    def walk(hash: str, prefix: str) -> None:
        if visit is not None:
            visit(hash)
        for e in get(hash):
            if e.dir:
                walk(e.hash, prefix + e.name + "/")
            else:
                out.append(FileEntry(prefix + e.name, e.hash, e.size))

    walk(root, "")
    out.sort(key=lambda f: _go_key(f.path))
    return out
