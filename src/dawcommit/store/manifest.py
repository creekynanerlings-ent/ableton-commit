"""The version record (snapshot manifest) kept in a project and in a team's
storage.

A version record stores the project folder as trees, one per folder (see
tree.py and R3V docs/design/tree-manifests.md), and names the top tree. In
memory a manifest always has the flat list of files.

Ported from R3V internal/manifest/manifest.go. A record's id is the SHA-256
of its encoding, so encode() must write exactly what Go's json.MarshalIndent
writes (see gojson).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from .. import gojson

# The version record format this code writes (2: a version keeps its
# branch); it reads every format up to it.
FORMAT = 2

ACTOR_AGENT = "agent"


class NewerFormatError(Exception):
    """The version was made by a newer R3V."""

    def __init__(self, detail: str = "") -> None:
        msg = "this version was saved by a newer R3V: update R3V to open it"
        super().__init__(f"{detail}: {msg}" if detail else msg)


@dataclass(frozen=True)
class FileEntry:
    """One file of a version.

    Attributes:
        path: Its path in the project, slash-separated.
        hash: The SHA-256 of its content (hex).
        size: Its size in bytes.
    """
    path: str
    hash: str
    size: int

    def to_json(self) -> dict:
        """The entry as JSON, as R3V writes it."""
        return {"path": self.path, "hash": self.hash, "size": self.size}


@dataclass
class Actor:
    """What made a version on a member's behalf: an AI agent working for
    them. Every field may be empty, and a version without one encodes as
    before (its id unchanged)."""

    kind: str = ""  # ACTOR_AGENT
    tool: str = ""  # "claude-code"
    model: str = ""
    session: str = ""

    def empty(self) -> bool:
        """Whether every field is empty (the version was made by its member)."""
        return not (self.kind or self.tool or self.model or self.session)

    def to_json(self) -> dict:
        """The actor as JSON, its empty fields left out."""
        return {k: v for k, v in (("kind", self.kind), ("tool", self.tool), ("model", self.model),
                                  ("session", self.session)) if v}


@dataclass
class Manifest:
    """One snapshot. Its id is the SHA-256 of its encoding."""

    version: int = FORMAT
    parents: list[str] | None = None  # None encodes as null, [] as []
    author: str = ""  # the name at the time
    author_id: str = ""  # the team member's id; empty when none was chosen
    time: str = ""
    message: str = ""
    branch: str = ""  # key of the branch it was made on (format 2 on)
    actor: Actor | None = None  # the agent that made it for the member (None: the person)
    # Files inside the project folder. Records hold tree instead: files is
    # filled from the trees (None in a header).
    files: list[FileEntry] | None = None
    tree: str = ""  # the project folder's tree
    file_count: int = 0
    total_size: int = 0
    # Samples referenced by a set from outside the project, keyed by their
    # original absolute path (slash separated).
    external: list[FileEntry] | None = None
    packs: list[str] | None = None  # Live packs whose samples are referenced (not stored)
    missing: list[str] | None = None  # referenced samples not found when snapshotting
    id: str = ""

    def _actor(self) -> Actor | None:
        """The actor as encoded: an empty one is none, so that it can't
        change the id."""
        if self.actor is None or self.actor.empty():
            return None
        return self.actor

    def encode(self) -> bytes:
        """The canonical bytes whose hash is the snapshot id."""
        return _encode_record(_record(self, self._actor()))

    def seal(self) -> bytes:
        """Computes and sets the id; call after the manifest is complete."""
        data = self.encode()
        self.id = id_of(data)
        return data

    def file_map(self) -> dict[str, FileEntry]:
        """The version's files by path."""
        return {f.path: f for f in self.files or []}

    def objects(self) -> list[str]:
        """Every blob hash the snapshot needs (not its trees)."""
        return [f.hash for f in self.files or []] + [f.hash for f in self.external or []]


def _record(m: Manifest, actor: Actor | dict | None) -> dict:
    """A version record as stored, in Go's field order, omitempty applied."""
    r: dict = {"version": m.version, "parents": m.parents, "author": m.author}
    if m.author_id:
        r["author_id"] = m.author_id
    r["time"] = m.time
    r["message"] = m.message
    if m.branch:
        r["branch"] = m.branch
    if actor is not None:
        r["actor"] = actor if isinstance(actor, dict) else actor.to_json()
    r["files"] = m.file_count
    r["size"] = m.total_size
    r["tree"] = m.tree
    if m.external:
        r["external"] = [f.to_json() for f in m.external]
    if m.packs:
        r["packs"] = list(m.packs)
    if m.missing:
        r["missing"] = list(m.missing)
    return r


def _encode_record(r: dict) -> bytes:
    """A record as R3V writes it: indented JSON and a newline."""
    return (gojson.marshal_indent(r) + "\n").encode()


def id_of(data: bytes) -> str:
    """A version's id: the SHA-256 of its record's bytes.

    Args:
        data: The encoded record.

    Returns:
        The hash, in hex.
    """
    return hashlib.sha256(data).hexdigest()


# A version's message is a title, its first line, and details, the rest
# (Git's way: no field of their own).


def title(message: str) -> str:
    """The first line of message."""
    return message.split("\n", 1)[0].rstrip("\r ")


def details(message: str) -> str:
    """Message after its title, blank lines around it left out."""
    parts = message.split("\n", 1)
    return parts[1].strip("\r\n") if len(parts) == 2 else ""


def message(*parts: str) -> str:
    """Joins a title and details into a version's message, a blank line
    between each part (as `git commit -m … -m …`); empty parts are left
    out."""
    return "\n\n".join(p.strip() for p in parts if p.strip())


# Decoding with Go's rules: a field matches its key exactly, else any key
# that equals it ignoring case; unknown keys are ignored; a value of the
# wrong type fails.


class _Bad(Exception):
    """A field of the wrong type, while decoding a record with Go's rules."""
    pass


def _field(obj: dict, name: str):
    """A field of a JSON object, matched as Go does: exactly, else ignoring case.

    Args:
        obj: The object.
        name: The field's name, lowercase.

    Returns:
        Whether it's there, and its value.
    """
    if name in obj:
        return True, obj[name]
    for k, v in obj.items():
        if k.lower() == name:
            return True, v
    return False, None


def _int(v) -> int:
    """A JSON integer field (null is 0).

    Raises:
        _Bad: It isn't an integer.
    """
    if v is None:
        return 0
    if isinstance(v, bool) or not isinstance(v, int):
        raise _Bad()
    return v


def _str(v) -> str:
    """A JSON string field (null is "").

    Raises:
        _Bad: It isn't a string.
    """
    if v is None:
        return ""
    if not isinstance(v, str):
        raise _Bad()
    return v


def _strs(v) -> list[str] | None:
    """A JSON list of strings (null stays None).

    Raises:
        _Bad: It isn't a list of strings.
    """
    if v is None:
        return None
    if not isinstance(v, list):
        raise _Bad()
    return [_str(x) for x in v]


def _entries(v) -> list[FileEntry] | None:
    """A JSON list of file entries (null stays None, a null entry is an empty one).

    Raises:
        _Bad: It isn't a list of entry objects.
    """
    if v is None:
        return None
    if not isinstance(v, list):
        raise _Bad()
    out = []
    for e in v:
        if e is None:
            out.append(FileEntry("", "", 0))
            continue
        if not isinstance(e, dict):
            raise _Bad()
        out.append(FileEntry(_str(_field(e, "path")[1]), _str(_field(e, "hash")[1]), _int(_field(e, "size")[1])))
    return out


def _decode(data: bytes) -> tuple[Manifest, dict | None]:
    """A record's fields, and its actor as Go would re-encode it (None when
    absent or null)."""
    try:
        obj = json.loads(data, parse_float=_reject_float)
    except (ValueError, UnicodeDecodeError):
        raise _Bad() from None
    if not isinstance(obj, dict):
        raise _Bad()
    get = lambda name: _field(obj, name)[1]  # noqa: E731
    m = Manifest(
        version=_int(get("version")),
        parents=_strs(get("parents")),
        author=_str(get("author")),
        author_id=_str(get("author_id")),
        time=_str(get("time")),
        message=_str(get("message")),
        branch=_str(get("branch")),
        tree=_str(get("tree")),
        file_count=_int(get("files")),
        total_size=_int(get("size")),
        external=_entries(get("external")),
        packs=_strs(get("packs")),
        missing=_strs(get("missing")),
    )
    a = get("actor")
    actor_json = None
    if a is not None:
        if not isinstance(a, dict):
            raise _Bad()
        m.actor = Actor(*(_str(_field(a, k)[1]) for k in ("kind", "tool", "model", "session")))
        actor_json = m.actor.to_json()
    return m, actor_json


def _reject_float(s: str):
    """Refuses a number with a fraction or exponent, where an integer belongs.

    Raises:
        _Bad: Always.
    """
    raise _Bad()


def restore(id: str, data: bytes) -> tuple[bytes | None, bool]:
    """Gives back a record's own bytes when data has the same fields and
    values only laid out differently, as a code formatter run over the
    project folder (.r3v included) leaves it: the id says whether it is so."""
    try:
        m, actor = _decode(data)
    except _Bad:
        return None, False
    out = _encode_record(_record(m, actor))
    return out, id_of(out) == id


def parse(id: str, data: bytes) -> Manifest:
    """Decodes a manifest and checks it against its id. It comes without
    files (read its trees for them)."""
    got = id_of(data)
    if got != id:
        raise ValueError(f"manifest {short(id)}: content hash is {short(got)}")
    try:
        m, _ = _decode(data)
    except _Bad:
        raise ValueError(f"manifest {short(id)}: not valid JSON for a record") from None
    if m.version > FORMAT:
        raise NewerFormatError(f"version {short(id)}")
    if m.version < 1 or not valid_hash(m.tree):
        raise ValueError(f"manifest {short(id)}: not a version record (tree {m.tree!r})")
    m.id = id
    return m


_HEX64 = re.compile(r"[0-9a-fA-F]{64}")


def valid_hash(h: str) -> bool:
    """Whether a string is a SHA-256 in lowercase hex (64 characters)."""
    return bool(_HEX64.fullmatch(h))


def short(id: str) -> str:
    """A version or content id as shown: its first 10 characters."""
    return id[:10]


__all__ = [
    "FORMAT", "ACTOR_AGENT", "NewerFormatError", "FileEntry", "Actor", "Manifest", "id_of",
    "title", "details", "message", "restore", "parse", "valid_hash", "short",
]
