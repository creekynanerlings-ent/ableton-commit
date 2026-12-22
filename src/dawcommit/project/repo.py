"""A repository inside an Ableton project folder: its errors and config,
opening it, version records, folder lists, stored files, scanning the
working files, and the lock. (What changed: status.py; committing:
commit.py; the history: log.py. Repo puts them together: __init__.py.)

Ported from R3V internal/project (project.go, snapshot.go, trees.go,
objects.go, worktree.go, status.go, renames.go, lock.go and the history
part of sync.go), for projects on this computer: R3V's teams, workspaces,
agent steps and locks are left out. The .r3v folder is R3V's:

    .r3v/config.json             the project (R3V's fields kept as read)
    .r3v/HEAD                    the version the files are on
    .r3v/snapshots/<id>.json     version records
    .r3v/trees/<ab>/<rest>       folder lists
    .r3v/objects/<ab>/<rest>     file contents
    .r3v/index.bin               file stat -> content hash
    .r3v/external/<hash>/<name>  samples from outside, put here for this computer
    .r3v/parked/                 changes kept while elsewhere
    .r3v/branches/<name>         this port's own: branches on this computer
                                 (R3V keeps branches in a team's storage)
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import getpass
import json
import os
import re
import secrets
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone

from .. import gojson
from ..diff.diff import SetDiff
from ..platform import flock
from ..store import manifest as mf
from ..store.manifest import FileEntry, Manifest, short
from ..store.store import Store, copy_atomic, hash_file, write_atomic
from ..store.store import remove as store_remove
from ..store.tree import build_trees, flatten, parse_tree
from .index import Entry, Index
from .rules import FILE_NAME as RULES_FILE
from .rules import Profile, ProfileError, looks_like_project

META_DIR = ".r3v"


# --- errors (each has a code for --json, as R3V's) ---


class R3VError(Exception):
    """An error from a project command, with a code the CLI and the server report.

    Attributes:
        code: The machine-readable error code (``--json`` and the API's
            ``error.code``); subclasses set their own.
    """
    code = "error"


class NotRepo(R3VError):
    """The folder isn't a tracked project (no ``.r3v`` folder in it or above it)."""
    code = "not_a_project"

    def __init__(self) -> None:
        super().__init__("not a r3v project (run `dcm init` in an Ableton project folder)")


class UnknownKind(R3VError):
    """The folder doesn't look like a project R3V knows (no Live set, no rules file)."""
    pass


class NothingToSnapshot(R3VError):
    """Raised by a commit when nothing changed since the last version."""
    code = "nothing_changed"

    def __init__(self) -> None:
        super().__init__("nothing changed since the last snapshot")


class Dirty(R3VError):
    """The project has changes not saved as a version, and the command needs none."""
    code = "unsaved_changes"

    def __init__(self, detail: str = "") -> None:
        msg = "working files have changes that are not in a snapshot"
        super().__init__(f"{msg} ({detail})" if detail else msg)


class OlderVersion(R3VError):
    """The project is on an older version, and the command needs the latest one."""
    code = "on_older_version"

    def __init__(self) -> None:
        super().__init__("the project is on an older version: go back to the latest version, or start a branch from here")


class SwitchUnfinished(R3VError):
    """A switch stopped half-way, so the files are partly another version."""
    code = "switch_unfinished"

    def __init__(self) -> None:
        super().__init__("a switch stopped half-way: the project's files are partly another version; put them back first")


class Busy(R3VError):
    """Another R3V command or window holds the project's lock.

    Attributes:
        holder: What ``lock-holder.json`` says about the holder (program,
            command, pid), or None when it couldn't be read.
    """
    code = "project_busy"

    def __init__(self, holder: dict | None = None) -> None:
        self.holder = holder
        if holder:
            super().__init__(f"another R3V is working on this project: {holder.get('program') or 'R3V'} "
                             f"{holder.get('command', '')} (pid {holder.get('pid')}); try again when it's done")
        else:
            super().__init__("another R3V window or command is working on this project; try again when it's done")


class FilesInUse(R3VError):
    """Files another program has open, so they can't be read or replaced.

    Attributes:
        paths: The project-relative paths that are in use.
    """
    def __init__(self, paths: list[str]) -> None:
        self.paths = paths
        super().__init__(f"{', '.join(paths)} is in use by another program (Live writing a Freeze file?): "
                         "close it, or wait until it is free, and try again")


class BadRules(R3VError):
    """The project's ``.r3v.yaml`` rules file can't be read or is invalid."""
    pass


def now_rfc3339() -> str:
    """The current UTC time, as R3V writes it.

    Returns:
        The time as ``YYYY-MM-DDTHH:MM:SSZ``.
    """
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_set(rel: str) -> bool:
    """Whether a path names a Live Set.

    Args:
        rel: A project-relative (or any) path.

    Returns:
        True for a ``.als`` file, in any letter case.
    """
    return os.path.splitext(rel)[1].lower() == ".als"


# --- config ---

# R3V's Config fields, in its order (the rest kept as read).
_CONFIG_FIELDS = ("project_id", "name", "author", "branch", "remote", "workspace_id", "tip", "steps")
_OMIT_EMPTY = {"name", "branch", "remote", "workspace_id", "tip", "steps"}


class Config:
    """The project's ``.r3v/config.json``: its id, name, author, branch and tip.

    Fields R3V knows are written in its order; any others read from the file
    are kept and written back after them.

    Attributes:
        data: The fields as read, by name.
    """
    def __init__(self, data: dict | None = None) -> None:
        self.data: dict = dict(data or {})

    def get(self, k: str, default=""):
        """A field's value.

        Args:
            k: The field's name.
            default: What to return when the field is missing or null.

        Returns:
            The value, or default.
        """
        v = self.data.get(k)
        return default if v is None else v

    def set(self, k: str, v) -> None:
        """Sets a field.

        Args:
            k: The field's name.
            v: Its new value.
        """
        self.data[k] = v

    @property
    def project_id(self) -> str:
        """The project's random id, made once by ``dcm init``."""
        return self.get("project_id")

    @property
    def name(self) -> str:
        """The project's name (its folder's, without " Project")."""
        return self.get("name")

    @property
    def author(self) -> str:
        """The author new versions are saved under, unless R3V_AUTHOR says otherwise."""
        return self.get("author")

    @property
    def branch(self) -> str:
        """The branch the project is on (empty for main)."""
        return self.get("branch")

    @branch.setter
    def branch(self, v: str) -> None:
        self.data["branch"] = v

    @property
    def tip(self) -> str:
        """On an older version: the latest version of the branch (empty when on the latest)."""
        return self.get("tip")

    @tip.setter
    def tip(self, v: str) -> None:
        self.data["tip"] = v

    @property
    def remote(self):
        """R3V's remote settings, kept as read (DAW Commit has no remotes)."""
        return self.data.get("remote")

    def encode(self) -> bytes:
        """The config as R3V writes it.

        Returns:
            Indented JSON with a trailing newline, R3V's fields first and empty
            optional ones left out.
        """
        out = {}
        for k in _CONFIG_FIELDS:
            v = self.data.get(k)
            if k in _OMIT_EMPTY and (v is None or v == "" or v == {} or v == []):
                continue
            out[k] = "" if v is None else v
        for k, v in self.data.items():
            if k not in out and k not in _CONFIG_FIELDS:
                out[k] = v
        return (gojson.marshal_indent(_json_safe(out)) + "\n").encode()


def _json_safe(v):
    """A copy of a JSON value with its dicts and lists copied too.

    Args:
        v: A value read from JSON.

    Returns:
        The same value, with no container shared with the input.
    """
    if isinstance(v, dict):
        return {k: _json_safe(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_json_safe(x) for x in v]
    return v


# --- changes ---


@dataclass
class Change:
    """One path's change between a version and the files on disk.

    Attributes:
        path: The project-relative path.
        status: ``added``, ``modified``, ``deleted``, ``untracked`` (on disk,
            but the rules now leave it out) or ``renamed``.
        from_: For ``renamed``: the path it was moved from.
        edited: For ``renamed``: its content changed too.
        set_diff: For a modified Live Set: what changed in it.
    """
    path: str
    # "added" | "modified" | "deleted" | "untracked" (still on disk, but the
    # rules now leave it out) | "renamed" (moved from from_; edited when its
    # content changed too).
    status: str
    from_: str = ""
    edited: bool = False
    set_diff: SetDiff | None = None  # for a modified Live Set


# --- the repository ---

HASH_WORKERS = min(os.cpu_count() or 4, 8)


@dataclass
class Scanned:
    """A file found by scanning the project folder.

    Attributes:
        rel: The project-relative path, slash-separated.
        size: Its size in bytes.
        mtime: Its modification time in nanoseconds.
        ignored: The rules leave it out of versions.
    """
    rel: str
    size: int
    mtime: int
    ignored: bool = False


class _Base:
    """The repository's state and its core; the other parts are mixins."""

    root: str
    dir: str
    store: Store
    config: Config
    only: list[str] | None
    in_use: list[str]

    def __init__(self, root: str, config: Config) -> None:
        self.root = root
        self.dir = os.path.join(root, META_DIR)
        self.config = config
        self.store = Store.open(os.path.join(self.dir, "objects"))
        self.only: list[str] | None = None  # the next commit: only these paths' changes
        self.in_use: list[str] = []
        self._profile: Profile | None = None
        self._profile_err: ProfileError | None = None
        self._headers: dict[str, Manifest] = {}
        self._trees: dict[str, list] = {}

    # --- opening ---

    @classmethod
    def init(cls, root: str, author: str = ""):
        """Starts tracking a project folder: makes its ``.r3v`` folder and config.

        Args:
            root: The project folder.
            author: The author to save versions under (default: R3V_AUTHOR or the
                login name).

        Returns:
            The new repository.

        Raises:
            R3VError: The folder is already tracked.
            UnknownKind: The folder doesn't look like a Live project.
        """
        root = os.path.abspath(root)
        if os.path.exists(os.path.join(root, META_DIR)):
            raise R3VError(f"{root} is already a r3v project")
        if not looks_like_project(root):
            raise UnknownKind(f'{root} does not look like a project R3V knows (for Ableton Live: a .als file or '
                              f'"Ableton Project Info"; or add a {RULES_FILE})')
        cfg = Config({"project_id": secrets.token_hex(16), "name": project_name(root),
                      "author": author or default_author()})
        r = cls.__new__(cls)
        os.makedirs(os.path.join(root, META_DIR, "objects"), exist_ok=True)
        os.makedirs(os.path.join(root, META_DIR, "snapshots"), exist_ok=True)
        cls.__init__(r, root, cfg)
        r.save_config()
        return r

    @classmethod
    def open(cls, dir: str = "."):
        """The repository containing dir (searching upward)."""
        d = os.path.abspath(dir)
        while not os.path.isdir(os.path.join(d, META_DIR)):
            parent = os.path.dirname(d)
            if parent == d:
                raise NotRepo()
            d = parent
        with open(os.path.join(d, META_DIR, "config.json"), "rb") as f:
            cfg = Config(json.loads(f.read()))
        if os.path.exists(os.path.join(d, META_DIR, "workspace.json")):
            raise R3VError("this folder is an R3V workspace: open it with R3V")
        return cls(d, cfg)

    def save_config(self) -> None:
        """Writes the config to ``.r3v/config.json`` (atomically)."""
        write_atomic(os.path.join(self.dir, "config.json"), self.config.encode())

    def abs(self, rel: str) -> str:
        """A slash-separated project-relative path as an OS path."""
        return os.path.join(self.root, *rel.split("/"))

    # --- identity ---

    def identity(self) -> tuple[str, str]:
        """Who commits here: R3V_AUTHOR, else the project's author."""
        a = os.environ.get("R3V_AUTHOR", "")
        return "", a or self.config.author

    # --- rules ---

    def rules(self) -> Profile:
        """The project's rules (which files to keep, and how), loaded once.

        Returns:
            The rules profile; a broken rules file leaves the default profile and
            records the error.
        """
        if self._profile is None:
            self._profile, self._profile_err = Profile.load(self.root)
        return self._profile

    def forget_profile(self) -> None:
        """Drops the loaded rules, so the next ``rules()`` reads the rules file again."""
        self._profile = None
        self._profile_err = None

    def check_profile(self) -> None:
        """A broken .r3v.yaml refuses commits (status still shows changes)."""
        from .. import R3V_COMPATIBLE

        p = self.rules()
        if self._profile_err is not None:
            raise BadRules(str(self._profile_err))
        v = p.needs_newer(R3V_COMPATIBLE)
        if v:
            raise BadRules(f"this project's .r3v.yaml needs R3V {v} or later; "
                           f"DAW Commit reads R3V {R3V_COMPATIBLE}'s: update DAW Commit first")

    # --- HEAD, branch ---

    def head(self) -> str:
        """The version the project is on.

        Returns:
            The version's id, or "" before the first version.
        """
        try:
            with open(os.path.join(self.dir, "HEAD")) as f:
                return f.read().strip()
        except OSError:
            return ""

    def set_head(self, id: str) -> None:
        """Records the version the project is on.

        Args:
            id: The version's id.
        """
        write_atomic(os.path.join(self.dir, "HEAD"), (id + "\n").encode())

    def branch_name(self) -> str:
        """The branch the project is on (``main`` when the config names none)."""
        return self.config.branch or "main"

    def latest(self) -> str:
        """The newest version of the current branch: the version the project
        is on, unless goto moved it to an older one."""
        return self.config.tip or self.head()

    def on_older_version(self) -> bool:
        """Whether the project is on an older version of its branch (the config has a tip)."""
        return self.config.tip != ""

    def guard_latest(self) -> None:
        """Stops a command that needs the latest version.

        Raises:
            OlderVersion: The project is on an older version.
        """
        if self.on_older_version():
            raise OlderVersion()

    # --- version records ---

    def snapshot_path(self, id: str) -> str:
        """Where a version's manifest is kept.

        Args:
            id: The version's id.

        Returns:
            The path of ``.r3v/snapshots/<id>.json``.
        """
        return os.path.join(self.dir, "snapshots", id + ".json")

    def has_snapshot(self, id: str) -> bool:
        """Whether a version's manifest is on this computer."""
        return os.path.exists(self.snapshot_path(id))

    def stored_versions(self) -> list[str]:
        """The ids of every version kept on this computer.

        Returns:
            The ids, sorted (empty when there are none yet).
        """
        try:
            names = os.listdir(os.path.join(self.dir, "snapshots"))
        except OSError:
            return []
        return sorted(n[:-5] for n in names if n.endswith(".json") and mf.valid_hash(n[:-5]))

    def resolve(self, ref: str) -> str:
        """A full version id from a unique prefix, "HEAD" or "HEAD~N"."""
        if ref.startswith("HEAD~"):
            rest = ref[5:]
            m = re.match(r"\s*([+-]?\d+)", rest) if rest else None
            if rest and m is None:
                raise R3VError(f"bad ref {ref!r}")
            n = int(m.group(1)) if m else 1
            id = self.resolve("HEAD")
            while n > 0:
                h = self.header(id)
                if not h.parents:
                    raise R3VError(f"{ref}: history is not that long")
                id = h.parents[0]
                n -= 1
            return id
        if ref in ("HEAD", ""):
            head = self.head()
            if head:
                return head
            raise R3VError("no snapshots yet")
        found = [id for id in self.stored_versions() if id.startswith(ref)]
        if not found:
            raise R3VError(f'unknown snapshot "{ref}"')
        if len(found) > 1:
            raise R3VError(f'ambiguous snapshot "{ref}" ({len(found)} matches)')
        return found[0]

    def _read_snapshot(self, id: str) -> bytes:
        """A stored record as it was made: one a tool laid out again (a code
        formatter) is put back. Anything else as read, for parse to say."""
        with open(self.snapshot_path(id), "rb") as f:
            data = f.read()
        if mf.id_of(data) == id:
            return data
        fixed, ok = mf.restore(id, data)
        if not ok or fixed is None:
            return data
        write_atomic(self.snapshot_path(id), fixed)
        return fixed

    def read_record(self, id: str) -> Manifest:
        """A version record (without its files)."""
        m = mf.parse(id, self._read_snapshot(id))
        self._headers[id] = m
        return m

    def header(self, id: str) -> Manifest:
        """A version without its files: enough for history."""
        h = self._headers.get(id)
        if h is None:
            h = self.read_record(id)
        return h

    def load(self, id: str) -> Manifest:
        """A version with all its files."""
        m = self.read_record(id)
        h = Manifest(**{k: getattr(m, k) for k in m.__dataclass_fields__})
        self._headers[id] = m
        self.fill_files(h)
        return h

    def save(self, m: Manifest) -> None:
        """Seals m (its id) and stores it, as format 2: its folders' trees
        first."""
        m.version = mf.FORMAT
        if not m.branch:
            m.branch = self.branch_name()
        self.seal_trees(m)
        data = m.seal()
        mf.parse(m.id, data)
        write_atomic(self.snapshot_path(m.id), data)

    # --- trees ---

    def tree_path(self, h: str) -> str:
        """Where a folder list (tree) is kept.

        Args:
            h: The tree's hash.

        Returns:
            The path under ``.r3v/trees``, split by the hash's first two characters.
        """
        return os.path.join(self.dir, "trees", h[:2], h[2:])

    def tree(self, h: str):
        """A folder list (tree) of a version, read once and then cached.

        Args:
            h: The tree's hash.

        Returns:
            Its entries.

        Raises:
            R3VError: The tree is missing from this computer.
        """
        t = self._trees.get(h)
        if t is not None:
            return t
        try:
            with open(self.tree_path(h), "rb") as f:
                data = f.read()
        except OSError as e:
            raise R3VError(f"folder list {short(h)} of a version is missing: {e}") from None
        t = parse_tree(h, data)
        self._trees[h] = t
        return t

    def fill_files(self, m: Manifest) -> None:
        """Fills in a manifest's file list from its trees, when it has a root tree.

        Args:
            m: A manifest read without its files.
        """
        if m.tree:
            m.files = flatten(m.tree, self.tree)

    def seal_trees(self, m: Manifest) -> None:
        """Writes a manifest's file list as trees, and records the root and totals.

        Trees already on disk aren't written again.

        Args:
            m: A manifest with its files; its tree, file_count and total_size are set.
        """
        root, trees = build_trees(m.files or [])
        for h, data in trees.items():
            p = self.tree_path(h)
            if not os.path.exists(p):
                write_atomic(p, data)
        m.tree = root
        m.file_count = len(m.files or [])
        m.total_size = sum(f.size for f in m.files or [])

    def walk_trees(self, roots: list[str], fn) -> None:
        """Visits every tree reachable from some root trees, each once.

        Args:
            roots: The root trees' hashes.
            fn: Called with each tree's hash and entries.
        """
        seen: set[str] = set()
        stack = list(roots)
        while stack:
            h = stack.pop()
            if h in seen:
                continue
            seen.add(h)
            entries = self.tree(h)
            fn(h, entries)
            stack += [e.hash for e in entries if e.dir and e.hash not in seen]

    # --- objects ---

    def local_copy(self, h: str) -> str:
        """A file on this computer with the content h ("" if none): the store,
        or a project file still as it was hashed."""
        if self.store.has(h):
            return self.store.path(h)
        for rel, e in self.load_index().entries.items():
            if e.hash != h or is_set(rel) or (e.obj_size and e.obj_size != e.size):
                continue
            p = self.abs(rel)
            try:
                st = os.stat(p)
            except OSError:
                continue
            if st.st_size == e.size and st.st_mtime_ns == e.mtime:
                return p
        ext = os.path.join(self.dir, "external", h)
        if os.path.isdir(ext):
            for name in sorted(os.listdir(ext)):
                p = os.path.join(ext, name)
                if os.path.isfile(p):
                    return p
        return ""

    def copy_here(self, h: str) -> str:
        """A local file with an object's content.

        Args:
            h: The content's hash.

        Returns:
            The file's path, in the store or the project.

        Raises:
            R3VError: The content isn't on this computer.
        """
        p = self.local_copy(h)
        if not p:
            raise R3VError(f"object {short(h)} is not on this computer")
        return p

    def ensure_hashes(self, hashes) -> None:
        """Checks that every object is on this computer before a command uses them.

        Args:
            hashes: The content hashes needed (duplicates are fine).

        Raises:
            R3VError: Some are missing (the versions came from an R3V team).
        """
        missing = [h for h in dict.fromkeys(hashes) if not self.local_copy(h)]
        if missing:
            raise R3VError(f"{len(missing)} file(s) of this version are not on this computer "
                           f"(object {short(missing[0])}): its versions came from a team; open it with R3V")

    def open_object(self, h: str):
        """Opens an object's content for reading.

        Args:
            h: The content's hash.

        Returns:
            A binary file object; the caller closes it.
        """
        return open(self.copy_here(h), "rb")

    def read_object(self, h: str) -> bytes:
        """An object's whole content.

        Args:
            h: The content's hash.

        Returns:
            The bytes.
        """
        with self.open_object(h) as f:
            return f.read()

    def export_object(self, h: str, dst: str) -> None:
        """Writes the content h to dst (from the store, or a file here with
        the same content), copied by the system where it can."""
        src = self.copy_here(h)
        if os.path.normcase(os.path.abspath(dst)) == os.path.normcase(src):
            return
        copy_atomic(src, dst)

    def store_file(self, abs: str) -> tuple[str, int]:
        """Puts a file's content in the store.

        Args:
            abs: The file's path.

        Returns:
            Its content hash and size.
        """
        return self.store.put_file(abs)

    # --- the working files ---

    @contextlib.contextmanager
    def every_change(self) -> Iterator[None]:
        """For a while, all the changes, not only the paths the next commit
        is limited to (only): for parking or keeping work, which is all of it."""
        only = self.only
        self.only = None
        try:
            yield
        finally:
            self.only = only

    def load_index(self) -> Index:
        """The project's index (file stat to content hash), from ``.r3v/index.bin``."""
        return Index.load(self.dir)

    def scan(self, with_ignored: bool = False) -> list[Scanned]:
        """Working files as slash-separated paths relative to the root,
        sorted. with_ignored also lists the files the rules leave out, but not
        the folders they leave out whole."""
        rules = self.rules()
        out: list[Scanned] = []
        stack = [""]
        while stack:
            rel = stack.pop()
            try:
                entries = list(os.scandir(self.abs(rel) if rel else self.root))
            except FileNotFoundError:
                if rel == "":
                    raise
                continue  # a folder removed meanwhile is fine
            for d in entries:
                p = f"{rel}/{d.name}" if rel else d.name
                try:
                    if d.is_dir(follow_symlinks=False):
                        if p != META_DIR and not rules.skip_dir(p):
                            stack.append(p)
                        continue
                    if not d.is_file(follow_symlinks=False):
                        continue
                    ignored = rules.ignored(p, False)
                    if ignored and not with_ignored:
                        continue
                    st = d.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                out.append(Scanned(_nfc(p), st.st_size, st.st_mtime_ns, ignored))
        out.sort(key=lambda s: s.rel.encode("utf-8", "surrogateescape"))
        return out

    def hash_scanned(self, ix: Index, files: list[Scanned]) -> list[FileEntry]:
        """Hashes scanned files (those not hashed since they changed). A file
        another program holds is skipped, not an error: it counts as it is in
        the version you are on until it can be read; in_use lists it."""
        self.in_use = []
        out: list[FileEntry | None] = [None] * len(files)
        todo = []
        for i, f in enumerate(files):
            c = ix.cached(f.rel, f.size, f.mtime)
            if c is not None:
                out[i] = FileEntry(f.rel, c[0], c[1])
            else:
                todo.append(i)

        def work(i: int):
            abs = self.abs(files[i].rel)
            st = os.stat(abs)  # the time before hashing: changed meanwhile, hashed again next time
            h, n = hash_file(abs)
            return st, h, n

        if todo:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(HASH_WORKERS, len(todo))) as pool:
                futures = {pool.submit(work, i): i for i in todo}
                for fut, i in futures.items():
                    try:
                        st, h, n = fut.result()
                    except FileNotFoundError:
                        continue  # removed meanwhile
                    except PermissionError as e:
                        if _in_use(e):
                            self.in_use.append(files[i].rel)
                            continue
                        raise
                    out[i] = FileEntry(files[i].rel, h, n)
                    ix.entries[files[i].rel] = Entry(st.st_size, st.st_mtime_ns, h, 0)
                    ix.dirty = True
        result = [f for f in out if f is not None]
        if self.in_use:
            result = self._without_in_use(result)
        return result

    def _without_in_use(self, files: list[FileEntry]) -> list[FileEntry]:
        """The files in use as they are in the version you are on; left out
        when it doesn't have them."""
        self.in_use.sort()
        head = self.load(self.head()).file_map() if self.head() else {}
        skip = set(self.in_use)
        out = [f for f in files if f.path not in skip]
        out += [head[p] for p in self.in_use if p in head]
        out.sort(key=lambda f: f.path.encode("utf-8", "surrogateescape"))
        return out

    def working_files(self, ix: Index) -> list[FileEntry]:
        """The files on disk that versions keep, with their content hashes.

        Args:
            ix: The index, so files that haven't changed aren't hashed again.

        Returns:
            One entry per file.
        """
        return self.hash_scanned(ix, self.scan())

    # --- the project lock ---

    def lock(self, wait: float = 10.0, command: str = ""):
        """Keeps other programs from changing the project until the returned
        function is called."""
        try:
            unlock = flock.lock(os.path.join(self.dir, "lock"), wait)
        except flock.BusyError:
            raise Busy(self.lock_holder()) from None
        path = os.path.join(self.dir, "lock-holder.json")
        h = {"program": "cli", "command": command, "pid": os.getpid(), "since": now_rfc3339()}
        try:
            write_atomic(path, (json.dumps(h) + "\n").encode())
        except OSError:
            pass

        def release() -> None:
            try:
                store_remove(path)
            except OSError:
                pass
            unlock()

        return release

    def lock_holder(self) -> dict | None:
        """Who holds the project's lock, as they recorded it.

        Returns:
            The holder's record (program, command, pid, since), or None when there
            is none or it can't be read.
        """
        try:
            with open(os.path.join(self.dir, "lock-holder.json"), "rb") as f:
                h = json.loads(f.read())
        except (OSError, ValueError):
            return None
        return h if isinstance(h, dict) and h.get("pid") else None

    # (mixins: unfinished_switch, set_branch_head)


def _in_use(e: OSError) -> bool:
    """Another program holds the file so it can't be read now (only Windows
    locks files that way: a sharing violation)."""
    return sys.platform == "win32" and getattr(e, "winerror", 0) in (32, 33)


def _nfc(p: str) -> str:
    """macOS file systems may give names decomposed (NFD); versions keep them
    composed (NFC), as Windows and Linux names usually are."""
    if sys.platform == "darwin":
        import unicodedata

        return unicodedata.normalize("NFC", p)
    return p


def from_slash(p: str) -> str:
    """A path written with / (as versions store them) in this system's form."""
    return p.replace("/", os.sep)


def project_name(root: str) -> str:
    """A display name from an Ableton project folder ("My Song Project" ->
    "My Song")."""
    return os.path.basename(root).removesuffix(" Project")


def default_author() -> str:
    """The author for a new project.

    Returns:
        R3V_AUTHOR if set, else the login name (without a Windows domain), else
        ``unknown``.
    """
    a = os.environ.get("R3V_AUTHOR", "")
    if a:
        return a
    try:
        name = getpass.getuser()
    except (OSError, KeyError, ImportError):  # no login name (a service, a container)
        return "unknown"
    return re.split(r"[\\/]", name)[-1] or "unknown"

