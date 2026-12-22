"""How each file of a project is treated: which files are left out of
versions, which handlers apply (Live Sets merged track by track).

A project may have a .r3v.yaml in its folder; it is versioned with the
project, so the whole team uses the same rules:

    requires: "0.1.0"         # oldest R3V that understands this file
    presets:
      ./: ableton             # which preset applies to which folder
    rules:                    # yours, above every preset; later ones win
      - ignore: "**/Exports/"
      - track: "**/*.asd"     # undo an ignore from a preset

Without the file the preset is detected from the folder (an Ableton
project uses the built-in "ableton" preset).

Ported from R3V internal/profile/profile.go, with the Ableton preset only
(R3V's Unity, Unreal, Godot, design and code presets are left out).
"""

from __future__ import annotations

import glob
import os
import re
from dataclasses import dataclass, field

import yaml

FILE_NAME = ".r3v.yaml"


class ProfileError(ValueError):
    """The rules file can't be read, or something in it is invalid."""
    pass


@dataclass
class Handler:
    """How a preset treats some files.

    Attributes:
        files: The patterns of the files it applies to.
        merge: How they're merged (``ableton-set``: track by track).
        samples: How their samples are found (``ableton``: from the set's file
            references).
    """
    files: list[str] = field(default_factory=list)
    merge: str = ""
    samples: str = ""


@dataclass
class Preset:
    """A named set of rules for one kind of project (only R3V's ``ableton`` here).

    Attributes:
        name: The preset's name, as a rules file names it.
        tool: The program the project belongs to, for people.
        detect: Paths whose presence says a folder is this kind of project; a
            trailing ``/`` means a folder.
        ignore: Patterns of files left out of versions.
        handlers: How particular files are treated.
        running: The name of the program to check for before rewriting files.
        kinds: File kinds (``set``, ``audio``, ...) by their patterns.
        open_files: Patterns of the files that program keeps open.
        priority: Which preset wins when several detect the same folder.
    """
    name: str
    tool: str = ""
    detect: list[str] = field(default_factory=list)
    ignore: list[str] = field(default_factory=list)
    handlers: list[Handler] = field(default_factory=list)
    running: str = ""
    kinds: dict[str, list[str]] = field(default_factory=dict)
    open_files: list[str] = field(default_factory=list)
    priority: int = 0


# R3V's internal/profile/presets/ableton.yaml.
ABLETON = Preset(
    name="ableton",
    tool="Ableton Live",
    detect=["Ableton Project Info/", "*.als"],
    ignore=["/Backup/", "/vc-backups/", "*.asd"],
    handlers=[Handler(files=["*.als"], merge="ableton-set", samples="ableton")],
    running="ableton-live",
    kinds={
        "set": ["*.als"],
        "live": ["*.alc", "*.adv", "*.adg", "*.agr", "*.ams", "*.alp"],
        "audio": ["*.wav", "*.aif", "*.aiff", "*.mp3", "*.flac", "*.ogg", "*.m4a"],
        "midi": ["*.mid", "*.midi"],
    },
    open_files=["*.als"],
)

BUILTIN: dict[str, Preset] = {ABLETON.name: ABLETON}

# Presets R3V has that this port doesn't: named in a .r3v.yaml, they are
# refused (a teammate's rules for a Unity folder, say).
NOT_PORTED = {"unity", "unreal", "godot", "design", "code"}


@dataclass
class Rule:
    """One of the rules file's ``rules``: an ``ignore`` or a ``track`` pattern.

    Attributes:
        ignore: A pattern of files to leave out of versions.
        track: A pattern of files to keep after all (undoes an ignore).
    """
    ignore: str = ""
    track: str = ""

    def pattern(self) -> str:
        """The rule's pattern, whichever kind it is."""
        return self.ignore or self.track


@dataclass
class Applied:
    """Which preset applies to a folder of the project.

    Attributes:
        folder: The folder, relative to the project ("" for the project folder).
        preset: The preset's name.
        detected: It was detected from the folder, not named in a rules file.
    """
    folder: str  # "" is the project folder
    preset: str
    detected: bool = False

    def to_json(self) -> dict:
        """The entry as JSON, for ``--json`` output."""
        return {"folder": self.folder, "preset": self.preset, "detected": self.detected}


@dataclass
class Decision:
    """Whether a path is left out of versions, and the rule that decides it.

    Attributes:
        ignored: It's left out.
        by: The deciding rule, for people (e.g. ``rule 2: ignore "**/Exports/"``).
    """
    ignored: bool
    by: str  # e.g. `rule 2: ignore "**/Exports/"`

    def to_json(self) -> dict:
        """The decision as JSON, for ``--json`` output."""
        return {"ignored": self.ignored, "by": self.by}


@dataclass
class _Applied:
    """A preset applied to a folder, with the preset itself.

    Attributes:
        applied: The folder and the preset's name.
        preset: The preset (None for one this port doesn't have).
    """
    applied: Applied
    preset: Preset | None


class Profile:
    """The resolved rules of a project."""

    def __init__(self, root: str) -> None:
        self.root = root
        self.requires = ""
        self.rules: list[Rule] = []
        self.from_file = False
        self.named: dict[str, bool] | None = None
        self._applied: list[_Applied] = []  # longest folder first

    # --- loading ---

    @classmethod
    def load(cls, root: str) -> tuple[Profile, ProfileError | None]:
        """root's .r3v.yaml, or the detected profile when there is none. With a
        broken file: the detected profile and the error, so the project still
        shows what changed while committing is refused."""
        try:
            with open(os.path.join(root, FILE_NAME), "rb") as f:
                data = f.read()
        except FileNotFoundError:
            return cls.detect(root), None
        except OSError as e:
            return cls.detect(root), ProfileError(str(e))
        try:
            return cls.parse(data, root), None
        except ProfileError as e:
            return cls.detect(root), e

    @classmethod
    def parse(cls, data: bytes, root: str) -> Profile:
        """Rules from the contents of a ``.r3v.yaml``.

        Args:
            data: The file's contents.
            root: The project folder (for detecting presets of folders the file
                doesn't name).

        Returns:
            The rules.

        Raises:
            ProfileError: The file isn't valid YAML, has an unknown field, a bad
                pattern or version, or names a preset this port lacks.
        """
        try:
            f = yaml.safe_load(data.decode("utf-8")) if data.strip() else {}  # an empty file: all defaults
        except (yaml.YAMLError, UnicodeDecodeError) as e:
            raise ProfileError(f"{FILE_NAME}: {_plain_yaml_error(e)}") from None
        if f is None:
            f = {}
        if not isinstance(f, dict):
            raise ProfileError(f"{FILE_NAME}: not a list of fields")
        known = {"requires", "presets", "rules", "gitignore", "file_locks", "workspaces", "handlers"}
        for k in f:
            if k not in known:
                raise ProfileError(f'{FILE_NAME}: unknown field "{k}"')
        p = cls(root)
        p.from_file = True
        p.requires = str(f.get("requires") or "").strip()
        if p.requires and _parse_version(p.requires) is None:
            raise ProfileError(f'{FILE_NAME}: requires: "{p.requires}" is not a version like "0.7"')
        for i, r in enumerate(f.get("rules") or [], 1):
            if not isinstance(r, dict) or set(r) - {"ignore", "track"}:
                raise ProfileError(f"{FILE_NAME}: rule {i}: write either ignore: or track: (one per rule)")
            rule = Rule(ignore=str(r.get("ignore") or ""), track=str(r.get("track") or ""))
            if bool(rule.ignore) == bool(rule.track):  # exactly one of the two
                raise ProfileError(f"{FILE_NAME}: rule {i}: write either ignore: or track: (one per rule)")
            try:
                check_pattern(rule.pattern())
            except ProfileError as e:
                raise ProfileError(f"{FILE_NAME}: rule {i}: {e}") from None
            p.rules.append(rule)
        if f.get("gitignore"):
            raise ProfileError(f"{FILE_NAME}: gitignore: is not supported by DAW Commit yet")
        if f.get("handlers"):
            raise ProfileError(f"{FILE_NAME}: handlers: are still in testing in R3V (its Nightly channel)")
        presets = f.get("presets") or {}
        if not isinstance(presets, dict):
            raise ProfileError(f"{FILE_NAME}: presets: a folder and a preset per line")
        # No presets: field: the presets are detected from the folders, as with no file.
        if not presets:
            p._applied = cls.detect(root)._applied
        else:
            p.named = named = {}
        for folder, name in presets.items():
            folder = _clean_folder(str(folder))
            named[folder.lower()] = True
            name = str(name)
            if name == "none":  # "none": no preset for this folder
                p._applied.append(_Applied(Applied(folder, "none"), None))
                continue
            if name not in BUILTIN:
                if name in NOT_PORTED:
                    raise ProfileError(f'{FILE_NAME}: presets: "{name}" is R3V\'s; DAW Commit knows only ableton')
                raise ProfileError(f'{FILE_NAME}: presets: "{name}" is not a preset R3V knows (known: '
                                   f'{", ".join(sorted(BUILTIN))})')
            p._applied.append(_Applied(Applied(folder, name), BUILTIN[name]))
        p._sort()
        return p

    @classmethod
    def detect(cls, root: str) -> Profile:
        """The preset of a project without .r3v.yaml."""
        p = cls(root)
        for name in sorted(BUILTIN, key=lambda n: -BUILTIN[n].priority):
            if _detects(BUILTIN[name], root):
                p._applied.append(_Applied(Applied("", name, True), BUILTIN[name]))
                break
        p._detect_inside()
        p._sort()
        return p

    def _detect_inside(self) -> None:
        """Live projects inside the project folder get their own rules there
        (their Backup folder)."""
        queue = [("", 0)]
        visited = 0
        names = sorted(BUILTIN, key=lambda n: -BUILTIN[n].priority)
        while queue and visited < SUBPROJECT_FOLDERS:
            rel, depth = queue.pop(0)
            try:
                entries = sorted(os.scandir(os.path.join(self.root, *rel.split("/"))), key=lambda e: e.name)
            except OSError:
                continue
            for e in entries:
                if not e.is_dir() or e.name.startswith("."):
                    continue
                sub = f"{rel}/{e.name}" if rel else e.name
                if self.ignored(sub, True):
                    continue
                visited += 1
                found = next((n for n in names if BUILTIN[n].priority >= 0 and
                              _detects(BUILTIN[n], os.path.join(self.root, *sub.split("/")))), "")
                if found:
                    self._applied.append(_Applied(Applied(sub, found, True), BUILTIN[found]))
                    self._sort()
                    continue  # its own rules from here on
                if depth + 1 < SUBPROJECT_DEPTH:
                    queue.append((sub, depth + 1))

    def _sort(self) -> None:
        """Orders the applied presets deepest folder first, so the nearest one is found first."""
        self._applied.sort(key=lambda a: -len(a.applied.folder))  # stable

    # --- questions ---

    def applied(self) -> list[Applied]:
        """Which preset applies to which folder, by folder."""
        return sorted((a.applied for a in self._applied), key=lambda a: a.folder)

    def _preset_for(self, rel: str) -> tuple[_Applied | None, str]:
        """The preset of the nearest folder containing rel, and rel relative
        to that folder."""
        for a in self._applied:
            f = a.applied.folder
            if f == "":
                return a, rel
            if rel.lower() == f.lower():
                return a, ""
            if len(rel) > len(f) and rel[: len(f) + 1].lower() == (f + "/").lower():
                return a, rel[len(f) + 1 :]
        return None, rel

    def explain(self, rel: str, is_dir: bool) -> Decision:
        """Whether rel (slash separated, relative to the project folder) is
        left out of versions, and why."""
        why = core(rel, is_dir)
        if why:
            return Decision(True, why)
        if rel == FILE_NAME:
            return Decision(False, FILE_NAME + " is always tracked")
        for i in range(len(self.rules) - 1, -1, -1):
            r = self.rules[i]
            if match_path(r.pattern(), rel, is_dir):
                if r.ignore:
                    return Decision(True, f"rule {i + 1}: ignore {_go_quote(r.ignore)}")
                return Decision(False, f"rule {i + 1}: track {_go_quote(r.track)}")
        a, sub = self._preset_for(rel)
        if a is not None and a.preset is not None and sub != "":
            for pat in a.preset.ignore:
                if match_path(pat, sub, is_dir):
                    return Decision(True, f"preset {a.applied.preset}: ignore {_go_quote(pat)}")
        return Decision(False, "no rule leaves it out")

    def ignored(self, rel: str, is_dir: bool) -> bool:
        """Whether a path is left out of versions.

        Args:
            rel: The path, slash-separated, relative to the project folder.
            is_dir: It's a folder.

        Returns:
            True when it's left out (``explain`` says why).
        """
        return self.explain(rel, is_dir).ignored

    def skip_dir(self, rel: str) -> bool:
        """Nothing inside the folder rel can be tracked, so scanning it can
        stop there. (With track rules a file inside an ignored folder may
        still be tracked, so only R3V's own folders are skipped then.)"""
        if core(rel, True):
            return True
        if any(r.track for r in self.rules):
            return False
        return self.ignored(rel, True)

    def handler(self, rel: str) -> Handler:
        """How a file is treated: the first handler of its folder's preset that matches it.

        Args:
            rel: The path, slash-separated, relative to the project folder.

        Returns:
            The handler, or an empty one when none applies.
        """
        a, sub = self._preset_for(rel)
        if a is not None and a.preset is not None:
            for h in a.preset.handlers:
                if any(match_path(pat, sub, False) for pat in h.files):
                    return h
        return Handler()

    def kind(self, rel: str) -> str:
        """How the app groups a file (set, audio, …; "other" when no preset
        says)."""
        a, sub = self._preset_for(rel)
        if a is not None and a.preset is not None:
            segs = sub.lower().split("/")
            for k in sorted(a.preset.kinds):
                for pat in a.preset.kinds[k]:
                    end = _ends_with(pat)
                    if end is not None:
                        if any(s.endswith(end) for s in segs):
                            return k
                    elif match_path(pat, sub, False):
                        return k
        return "other"

    def running(self) -> list[str]:
        """The programs to check for before rewriting files, one per applied preset that names one."""
        return [a.preset.running for a in self._applied if a.preset is not None and a.preset.running]

    def tool(self) -> str:
        """The program the project belongs to (the project folder's preset first; "" when none)."""
        for a in reversed(self._applied):  # the project folder's first
            if a.preset is not None and a.preset.tool:
                return a.preset.tool
        return ""

    def needs_newer(self, current: str) -> str:
        """The version the profile requires when newer than current ("" when
        current will do)."""
        if not self.requires:
            return ""
        want, have = _parse_version(self.requires), _parse_version(current)
        if want is None or have is None:
            return ""
        return self.requires if want > have else ""


SUBPROJECT_DEPTH = 3
SUBPROJECT_FOLDERS = 2000


def _detects(pr: Preset, root: str) -> bool:
    """Whether a preset detects a folder as its kind of project.

    Args:
        pr: The preset.
        root: The folder.

    Returns:
        True when any of its detect paths is there.
    """
    for d in pr.detect:
        if d.endswith("/"):
            if os.path.isdir(os.path.join(root, d.rstrip("/"))):
                return True
            continue
        if glob.glob(os.path.join(glob.escape(root), d)):
            return True
    return False


def looks_like_project(root: str) -> bool:
    """A preset recognizes the folder, or it has its own rules."""
    return os.path.exists(os.path.join(root, FILE_NAME)) or bool(Profile.detect(root).applied())


def core(rel: str, is_dir: bool) -> str:
    """What is always left out, whatever the rules say: R3V's own folder and
    temporary files, other version control, OS litter."""
    segs = rel.split("/")
    if segs[0] == ".r3v":
        return "R3V's own folder"
    if rel == ".claude/settings.local.json":
        return "an agent tool's settings for this copy"
    for i, s in enumerate(segs):
        if (i < len(segs) - 1 or is_dir) and s == ".git":
            return "another version control's folder"
    base = segs[-1].lower()
    if not is_dir:
        # "Icon\r": a macOS folder's custom icon (Finder, Google Drive). Its
        # name ends in a line break, which a version can't keep (R3V would
        # stop at it too).
        if base in ("desktop.ini", "thumbs.db", ".ds_store", "icon\r"):
            return "system file"
        if base.startswith(".r3v-"):
            return "R3V's temporary file"
        if base.endswith("~lock~"):
            return "an app's lock file (Affinity)"
    return ""


def _clean_folder(f: str) -> str:
    """A folder as written in a rules file, as a slash-separated relative path ("" for the project folder)."""
    f = f.strip().replace("\\", "/").strip("/").removeprefix("./")
    return "" if f == "." else f


def _ends_with(pat: str) -> str | None:
    """The file ending a simple ``*<ending>`` pattern matches.

    Args:
        pat: A pattern.

    Returns:
        The ending, lowercased, or None when the pattern is anything else.
    """
    pat = pat.strip().lower()
    if not pat.startswith("*"):
        return None
    end = pat[1:]
    if not end or any(c in end for c in "*?[\\/"):
        return None
    return end


def _parse_version(v: str) -> tuple[int, int, int] | None:
    """A version like ``0.1.0`` or ``v1.2`` (a ``-suffix`` ignored).

    Args:
        v: The version as written.

    Returns:
        Major, minor and patch, or None when it isn't a version.
    """
    parts = v.strip().removeprefix("v").split("-", 1)[0].split(".")
    if not parts or len(parts) > 3:
        return None
    out = [0, 0, 0]
    for i, s in enumerate(parts):
        s = s.split("-", 1)[0]
        if not re.fullmatch(r"\+?\d+", s):
            return None
        out[i] = int(s)
    return (out[0], out[1], out[2])


def _plain_yaml_error(e: Exception) -> str:
    """A YAML error's message on one line."""
    return " ".join(str(e).split())


def _go_quote(s: str) -> str:
    """%q of a plain string (patterns: no control characters)."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


# --- patterns ---
#
# Patterns work like .gitignore lines: "*.asd" (no slash) matches a name at
# any depth; "Exports/" matches folders only; a pattern with a slash
# ("Samples/*.wav", "/Backup/") is relative to the project (or the preset's
# folder); "**" matches any number of folders. Matching ignores case. A
# pattern matching a folder also matches everything inside it.


def check_pattern(p: str) -> None:
    """Checks that a pattern is valid.

    Args:
        p: The pattern.

    Raises:
        ProfileError: It's empty, or a segment isn't a valid Go path pattern.
    """
    if not p.strip():
        raise ProfileError("empty pattern")
    for seg in p.strip("/").split("/"):
        if seg == "**":
            continue
        try:
            go_match(seg, "")
        except ValueError:
            raise ProfileError(f"bad pattern {_go_quote(p)}") from None


def match_path(pattern: str, rel: str, is_dir: bool) -> bool:
    """Whether a path matches a rules pattern, the way R3V (and .gitignore) does.

    Matching ignores letter case. A pattern with a ``/`` inside is anchored at
    the project folder and may use ``**``; one without matches the path's name
    or any folder above it; a trailing ``/`` matches folders only.

    Args:
        pattern: The pattern.
        rel: The path, slash-separated, relative to the project folder.
        is_dir: It's a folder.

    Returns:
        True when it matches.
    """
    pattern = pattern.strip().lower()
    rel = rel.lower()
    dir_only = pattern.endswith("/")
    pattern = pattern.removesuffix("/")
    anchored = "/" in pattern
    pattern = pattern.removeprefix("/")
    pat = pattern.split("/")
    segs = rel.split("/")
    # rel itself, then each folder above it.
    for n in range(len(segs), 0, -1):
        is_folder = n < len(segs) or is_dir
        if dir_only and not is_folder:
            continue
        cand = segs[:n]
        if anchored:
            if _glob_segs(pat, cand):
                return True
        elif _match(pat[0], cand[n - 1]):
            return True
    return False


def _glob_segs(pat: list[str], segs: list[str]) -> bool:
    """Path segments against pattern segments with "**"."""
    if not pat:
        return not segs
    if pat[0] == "**":
        return any(_glob_segs(pat[1:], segs[i:]) for i in range(len(segs) + 1))
    if not segs or not _match(pat[0], segs[0]):
        return False
    return _glob_segs(pat[1:], segs[1:])


def _match(pattern: str, name: str) -> bool:
    """Go's path.Match of a name, with a malformed pattern matching nothing."""
    try:
        return go_match(pattern, name)
    except ValueError:
        return False


_match_cache: dict[str, re.Pattern] = {}


def go_match(pattern: str, name: str) -> bool:
    """Go's path.Match: * and ? never match "/", [^...] negates, \\ escapes;
    ValueError for a malformed pattern."""
    rx = _match_cache.get(pattern)
    if rx is None:
        rx = re.compile(_translate(pattern), re.S)
        _match_cache[pattern] = rx
    return rx.fullmatch(name) is not None


def _translate(p: str) -> str:
    """A Go path.Match pattern as a regular expression.

    Args:
        p: The pattern.

    Returns:
        The regular expression's source.

    Raises:
        ValueError: The pattern is malformed.
    """
    out = []
    i = 0
    while i < len(p):
        c = p[i]
        if c == "*":
            out.append("[^/]*")  # * and ? never cross a folder: they stop at /
        elif c == "?":
            out.append("[^/]")
        elif c == "\\":  # \x: x itself
            i += 1
            if i >= len(p):
                raise ValueError("bad pattern")
            out.append(re.escape(p[i]))
        elif c == "[":  # a class: [abc], [a-z], or [^...] for any other character
            i += 1
            neg = i < len(p) and p[i] == "^"
            if neg:
                i += 1
            parts = []
            first = True
            # The class's characters and ranges, up to the closing ] (an empty class,
            # or a bare - or ] inside one, is an error, as in Go).
            while True:
                if i >= len(p):
                    raise ValueError("bad pattern")
                if p[i] == "]" and not first:
                    break
                first = False
                lo, i = _class_char(p, i)
                if i < len(p) and p[i] == "-":
                    hi, i = _class_char(p, i + 1)
                    if lo > hi:
                        raise ValueError("bad pattern")
                    parts.append(re.escape(lo) + "-" + re.escape(hi))
                else:
                    parts.append(re.escape(lo))
            # Go: a class never matches "/" (path.Match's separator).
            body = "".join(parts)
            out.append(f"(?!/)[^{body}]" if neg else f"(?!/)[{body}]")
        else:
            out.append(re.escape(c))
        i += 1
    return "".join(out)


def _class_char(p: str, i: int) -> tuple[str, int]:
    """One character of a ``[...]`` class, escapes taken into account.

    Args:
        p: The pattern.
        i: Where the character starts.

    Returns:
        The character and the index after it.

    Raises:
        ValueError: The pattern ends there, or has ``-`` or ``]`` where a
            character belongs.
    """
    if i >= len(p):
        raise ValueError("bad pattern")
    c = p[i]
    if c == "\\":
        i += 1
        if i >= len(p):
            raise ValueError("bad pattern")
        return p[i], i + 1
    if c in "-]":
        raise ValueError("bad pattern")
    return c, i + 1
