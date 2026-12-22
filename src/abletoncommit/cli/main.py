"""acm: the command line. For scripts, the app and the plugin, and AI agents
(--json); the same commands, words and JSON as R3V's r3v.

Everyday (inside a project folder):

    acm init                       start tracking this Ableton project
    acm status                     what changed since your last version
    acm diff [PATH...]             what changed in each file (sets: tracks, devices, clips)
    acm commit -m "added drums"    commit a version (PATH... for only those changes)
    acm log [-n N] [BRANCH]        versions, newest first
    acm log --file PATH            the versions that changed one file (through moves)
    acm show VERSION               what a version changed, file by file
    acm check                      the project check: sets, the Live that saved
                                   them, their plugins, where their samples are

Branches and versions:

    acm branch                     list branches
    acm branch new NAME [--from BRANCH|VERSION]
    acm branch archive|unarchive|delete NAME, acm branch archived
    acm switch NAME                follow another branch (changes are parked)
    acm merge NAME [--preview]     merge another branch into yours
    acm goto VERSION|latest        put the files as a version was (changes are parked)
    acm keep -m "back to the old mix"   on an older version: make it the latest
    acm parked [list|bring|discard] [BRANCH[@VERSION]]
    acm discard [--preview] [PATH...]   throw changes away
    acm backup VERSION|BRANCH      save a version's set in vc-backups (--collect: a
                                   project of its own with every sample copied in)
    acm export VERSION [FOLDER]    the same as backup --collect
    acm verify                     check the history on this computer
"""

from __future__ import annotations

import argparse
import os
import sys

from .. import __version__ as VERSION
from ..diff.textdiff import hunks as text_hunks
from ..diff.textdiff import split as text_split
from ..platform import livecheck
from ..project import MergeOptions, NothingToSnapshot, R3VError, Repo
from ..project.repo import is_set
from ..store import manifest as mf
from . import output as o

JSON_COMMANDS = {"status", "log", "commit", "init", "switch", "goto", "parked", "discard", "verify", "branch",
                 "merge", "undo", "diff", "version", "export", "backup", "keep", "show",
                 "check"}

# Commands that read: they never wait for the project's lock.
READING = {"status", "log", "diff", "verify", "version", "branch-list", "show", "check"}


class Parser(argparse.ArgumentParser):
    def error(self, message):  # a usage error, as a CLIError (with --json too)
        raise o.usage(f"usage: {message}")


def build_parser() -> Parser:
    # Options every command takes, before or after its name (--json is taken
    # out of the arguments first, as R3V does).
    common = Parser(add_help=False)
    common.add_argument("--wait", type=float, default=argparse.SUPPRESS,
                        help="seconds to wait for another command working on the project")
    common.add_argument("-C", dest="folder", default=argparse.SUPPRESS, help="the project folder (default: here)")
    p = Parser(prog="acm", description="Version control for Ableton Live projects (R3V's format).",
               formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("\n\n", 1)[1],
               parents=[common])
    p.add_argument("--json", action="store_true", help="one JSON object on stdout")
    sub = p.add_subparsers(dest="command", parser_class=Parser)
    _add = sub.add_parser
    sub.add_parser = lambda *a, **k: _add(*a, parents=[common], **k)  # type: ignore[method-assign]

    s = sub.add_parser("init", help="start tracking this project")
    s.add_argument("--author", default="")
    sub.add_parser("status", help="what changed since your last version")
    s = sub.add_parser("diff", help="what changed in each file")
    s.add_argument("paths", nargs="*")
    s.add_argument("--from", dest="frm", default="", help="compare two versions: from this one")
    s.add_argument("--to", default="", help="…to this one (default: the files now)")
    s = sub.add_parser("commit", aliases=["save", "snapshot"], help="commit a version")
    s.add_argument("-m", dest="message", action="append", default=[], help="title, then details (repeat)")
    s.add_argument("--local", action="store_true", help="(R3V's: on this computer only; always so here)")
    s.add_argument("paths", nargs="*")
    s = sub.add_parser("log", help="versions, newest first")
    s.add_argument("branch", nargs="?", default="")
    s.add_argument("-n", type=int, default=0)
    s.add_argument("--first-parent", action="store_true")
    s.add_argument("--all", action="store_true")
    s.add_argument("--file", default="", metavar="PATH", help="only the versions that changed this file")
    s = sub.add_parser("show", help="what a version changed, file by file")
    s.add_argument("ref", nargs="?", default="HEAD")
    sub.add_parser("check", help="the project check: sets, plugins, samples")
    s = sub.add_parser("branch", help="list, start, archive branches")
    s.add_argument("op", nargs="?", default="list", choices=["list", "new", "archive", "unarchive", "delete", "archived"])
    s.add_argument("name", nargs="*")
    s.add_argument("--from", dest="frm", default="")
    s = sub.add_parser("switch", help="follow another branch")
    s.add_argument("name", nargs="+")
    s.add_argument("--force", action="store_true", help="discard changes instead of parking them; skip the Live check")
    s = sub.add_parser("goto", aliases=["checkout"], help="put the project as a version was")
    s.add_argument("ref")
    s.add_argument("--force", action="store_true", help="discard changes instead of parking them; skip the Live check")
    s = sub.add_parser("keep", help="on an older version: make it the latest (a new version)")
    s.add_argument("-m", dest="message", action="append", default=[], help="title, then details (repeat)")
    s = sub.add_parser("merge", help="merge another branch into yours")
    s.add_argument("name", nargs="+")
    s.add_argument("-m", dest="message", action="append", default=[])
    s.add_argument("--preview", action="store_true")
    _merge_flags(s)
    s.add_argument("--force", action="store_true", help="skip the Live check")
    s = sub.add_parser("undo", help="a new version taking back what one version changed")
    s.add_argument("ref", help="the version to undo (id, HEAD, HEAD~N)")
    s.add_argument("-m", dest="message", action="append", default=[])
    s.add_argument("--preview", action="store_true")
    _merge_flags(s)
    s.add_argument("--force", action="store_true", help="skip the Live check")
    s = sub.add_parser("parked", help="changes kept while you were elsewhere")
    s.add_argument("op", nargs="?", default="list", choices=["list", "bring", "discard"])
    s.add_argument("place", nargs="?", default="")
    _merge_flags(s)
    s.add_argument("--force", action="store_true", help="skip the Live check")
    s = sub.add_parser("discard", help="throw changes away")
    s.add_argument("paths", nargs="*")
    s.add_argument("--preview", action="store_true")
    s.add_argument("--force", action="store_true", help="skip the Live check")
    s = sub.add_parser("backup", help="save a version's set as an .als, or as a project with its samples")
    s.add_argument("ref", help="a version, or a branch (its latest version)")
    s.add_argument("--collect", action="store_true",
                   help="a project of its own next to this one, every sample copied in (Collect All and Save)")
    s.add_argument("--out", default="", metavar="FOLDER", help="--collect: the folder to write")
    s = sub.add_parser("export", help="the same as backup --collect")
    s.add_argument("ref")
    s.add_argument("out", nargs="?", default="", metavar="FOLDER")
    sub.add_parser("verify", help="check the history on this computer")
    sub.add_parser("version", help="this program's version")
    s = sub.add_parser("serve", help="the app: a page for the browser and the plugin")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--open", action="store_true", help="open it in the browser")
    s.add_argument("--idle-exit", type=float, default=0, metavar="SECONDS",
                   help="stop after this long without a request (the plugin starts it so)")
    return p


def _merge_flags(s) -> None:
    s.add_argument("--strategy", default="fail", choices=["fail", "ours", "theirs", "both"],
                   help="when both sides changed the same track or file")
    s.add_argument("--resolve", action="append", default=[], metavar="KEY=CHOICE", help="decide one conflict")


def merge_options(args) -> MergeOptions:
    res = {}
    for r in args.resolve:
        k, sep, v = r.rpartition("=")
        if not sep or v not in ("ours", "theirs", "both"):
            raise o.usage(f"usage: --resolve KEY=ours|theirs|both (got {r!r})")
        res[k] = v
    return MergeOptions(strategy=args.strategy, resolutions=res)


def main(argv: list[str] | None = None, stdout=None, stderr=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    json_mode = "--json" in argv or "-json" in argv
    argv = [a for a in argv if a not in ("--json", "-json")]
    out = o.Out(json_mode, stdout, stderr)
    command = next((a for i, a in enumerate(argv) if not a.startswith("-")
                    and (i == 0 or argv[i - 1] not in ("-C", "--wait"))), "")
    try:
        args = build_parser().parse_args(argv)
        args.json = json_mode
        args.wait = getattr(args, "wait", 10.0)
        args.folder = getattr(args, "folder", ".")
    except o.CLIError as e:
        return out.fail(command or "acm", e)
    except SystemExit as e:  # --help
        return int(e.code or 0)
    command = {"save": "commit", "snapshot": "commit", "checkout": "goto"}.get(args.command, args.command)
    if not command:
        build_parser().print_help(file=out.stdout)
        return o.EXIT_USAGE
    if args.json and command not in JSON_COMMANDS:
        return out.fail(command, o.usage(f"usage: {command} has no --json"))
    try:
        return COMMANDS[command](args, out) or 0
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # every error is reported, with its code
        return out.fail(command, e)


# --- opening the project ---


class Session:
    """A project opened for a command: its lock taken (writing commands), and
    a switch left half-way put back first."""

    def __init__(self, args, out: o.Out, write: bool, command: str) -> None:
        self.repo = Repo.open(args.folder)
        self.release = None
        if write:
            self.release = self.repo.lock(args.wait, command)
        else:
            try:
                self.release = self.repo.lock(0, command)
            except Exception:  # someone else has it: read it as it is
                out.extra.update({"busy": True})
                holder = self.repo.lock_holder()
                if holder:
                    out.extra["holder"] = holder
        if self.release is not None:
            self._recover(out)

    def _recover(self, out: o.Out) -> None:
        r = self.repo
        id = r.unfinished_switch()
        if not id:
            return
        changed = r.changed_since_switch()
        if changed:
            out.extra["unfinished"] = {"version": id.removeprefix("work "), "code": "changed_since_switch",
                                       "message": "files changed after a switch stopped half-way", "paths": changed,
                                       "hint": o.HINTS["switch_unfinished"]}
            return
        notes = r.recover_switch()
        out.extra["recovered"] = {"action": "restored", "version": r.head(), "changes": id.startswith("work "),
                                  "relinked": notes}

    def __enter__(self) -> Repo:
        return self.repo

    def __exit__(self, *exc) -> None:
        if self.release is not None:
            self.release()


def guard_live(r: Repo, force: bool, why: str) -> None:
    """Refuses to rewrite the project's files while Live has one of its sets
    open, unless forced."""
    if force or "ableton-live" not in r.rules().running():
        return
    s = livecheck.open_set(r.root)
    if not s:
        return
    what = "a set of this project is open in Ableton Live" if s == "?" else f'"{s}" is open in Ableton Live'
    raise o.CLIError("set_open_in_live", f"{why}, but {what}.\nSave and close it in Live, then run this again "
                     "(or use --force if it is not open)", set=None if s == "?" else s)


def short(id: str) -> str:
    return id[:10]


# --- commands ---


def cmd_init(args, out: o.Out) -> int:
    r = Repo.init(args.folder, args.author)
    try:  # the app lists it from now on
        from ..server import registry

        registry.add(r.root)
    except OSError:
        pass
    res = {"project": r.config.name, "folder": r.root, "author": r.config.author, "connected": False,
           "next": [{"command": 'acm commit -m "First version"', "why": "commit the project as it is"}]}
    out.result("init", res, lambda: out.text(f"tracking {r.root} as {r.config.name!r}\n"
                                            '  next: acm commit -m "First version"'))
    return 0


def _status_result(r: Repo, changes) -> dict:
    res = {"project": r.config.name, "branch": r.branch_name(), "version": r.head(),
           "on_older_version": r.on_older_version()}
    if r.on_older_version():
        res["latest"] = r.config.tip
    res.update({"team": None, "connected": False, "changes": [_with_live(r, c) for c in changes]})
    if r.in_use:
        res["in_use"] = list(r.in_use)
    parked = [o.parked_json(p) for p in r.parked_sets()]
    if parked:
        res["parked"] = parked
    return res


def _with_live(r: Repo, c) -> dict:
    """A change, and for a set still there the Live that last saved it."""
    from ..als.als import creator_of

    out = o.change_json(c)
    if is_set(c.path) and c.status != "deleted":
        live = creator_of(r.abs(c.path))
        if live:
            out["live"] = live
    return out


def cmd_status(args, out: o.Out) -> int:
    with Session(args, out, False, "status") as r:
        changes = r.status(read_only=bool(out.extra.get("busy")))
        res = _status_result(r, changes)

        def text():
            where = r.branch_name() + (f" (on older version {short(r.head())})" if r.on_older_version() else "")
            out.text(f"on branch {where}" + (f", version {short(r.head())}" if r.head() else ", no version yet"))
            if not changes:
                out.text("nothing changed")
            for c in changes:
                line = f"  {c.status:9} {c.path}" + (f" (from {c.from_})" if c.from_ else "")
                out.text(line)
                if c.set_diff is not None:
                    for l in c.set_diff.render().split("\n"):
                        out.text("      " + l)
            for p in r.parked_sets():
                out.text(f"parked: {p['files']} file(s) on {p['branch']}" + (f"@{short(p['at'])}" if p.get('at') else ""))

        out.result("status", res, text)
    return 0


def cmd_diff(args, out: o.Out) -> int:
    from ..project.branches import file_changes

    with Session(args, out, False, "diff") as r:
        if args.frm:  # two versions, or a version and the files now
            a = r.load(r.resolve(args.frm))
            if args.to:
                b = r.load(r.resolve(args.to))
            else:
                b = mf.Manifest(files=r.working_files(r.load_index()))
            changes, new = file_changes(a, b), b.file_map()
        else:  # the files now against the version they are on
            a = r.load(r.head()) if r.head() else mf.Manifest(files=[])
            changes, new = r.status(read_only=True), {}
        old = a.file_map()

        def content(path: str) -> bytes:
            if path in new:
                return r.read_object(new[path].hash) if new[path].hash else (r.working_content(new[path]) or b"")
            return r.working_content(mf.FileEntry(path, "", 0)) or b""

        files = []
        for c in changes:
            if args.paths and not any(c.path == p or c.path.startswith(p.rstrip("/") + "/") for p in args.paths):
                continue
            f = {"path": c.path, "status": c.status}
            if c.from_:
                f["from"] = c.from_
            f["kind"] = r.rules().kind(c.path)
            src = c.from_ or c.path
            old_hash = old[src].hash if src in old else ""
            if is_set(c.path):
                d = c.set_diff
                if d is None and old_hash and c.status != "deleted":
                    if c.path in new:
                        d = r.stored_set_diff(old_hash, new[c.path].hash)
                    else:
                        d = r.working_set_diff(old_hash, "", c.path)
                if d is not None:
                    f["set_changes"] = [l for l in d.render().split("\n") if l.strip()]
            else:
                before = r.read_object(old_hash) if old_hash else b""
                after = b"" if c.status == "deleted" else content(c.path)
                tb, ta = _as_text(before), _as_text(after)
                if tb is not None and ta is not None:
                    hs = text_hunks(text_split(tb), text_split(ta), 3)
                    f["added"] = sum(1 for h in hs for l in h.lines if l.kind == "add")
                    f["removed"] = sum(1 for h in hs for l in h.lines if l.kind == "del")
                    f["hunks"] = [h.to_json() for h in hs]
            files.append(f)

        def text():
            for f in files:
                out.text(f"{f['status']} {f['path']}")
                for l in f.get("set_changes", []):
                    out.text("    " + l)
                for h in f.get("hunks", []):
                    for l in h["lines"]:
                        out.text({"same": "  ", "add": "+ ", "del": "- "}[l["kind"]] + l["text"])
                    out.text("")

        out.result("diff", {"files": files}, text)
    return 0


def _as_text(b: bytes) -> str | None:
    if b"\0" in b or len(b) > 1 << 20:
        return None
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return None


def cmd_commit(args, out: o.Out) -> int:
    message = mf.message(*args.message)
    if not message:
        raise o.usage("usage: a message is required: acm commit -m \"what changed\"")
    with Session(args, out, True, "commit") as r:
        frm = r.head()
        if args.paths:
            changes = r.status()
            known = {c.path for c in changes} | {c.from_ for c in changes if c.from_}
            only = []
            for p in args.paths:
                p = p.replace(os.sep, "/").strip("/")
                hits = [k for k in known if k == p or k.startswith(p + "/")]
                if not hits:
                    raise o.usage(f"usage: {p}: no changes there")
                only += hits
            r.only = sorted(set(only))
        try:
            m = r.snapshot(message)
        except NothingToSnapshot:
            res = {"action": "nothing-changed", "saved": None, "from": frm, "to": frm, "merged": [], "relinked": [],
                   "shared": False, "warnings": [_not_connected()]}
            out.result("commit", res, lambda: out.text("nothing changed since the last version"))
            return 0
        res = {"action": "local", "saved": o.version_json(m), "from": frm, "to": m.id, "merged": [], "relinked": [],
               "shared": False, "warnings": [_not_connected()]}
        out.result("commit", res, lambda: out.text(f"committed {short(m.id)}  {mf.title(m.message)}"
                                                   f"  ({m.file_count} files)"))
    return 0


def _not_connected() -> dict:
    return {"code": "not_connected", "reason": "the project is on no team: its versions stay on this computer"}


def cmd_log(args, out: o.Out) -> int:
    if args.file:
        return _file_log(args, out)
    with Session(args, out, False, "log") as r:
        heads = r.branch_heads()
        at = {}
        for name, h in heads.items():
            if h:
                at.setdefault(h, []).append(name)
        if args.all:
            versions = r.log_from(list(heads.values()) + [r.head()])
        elif args.branch:
            name = r.resolve_branch(args.branch)
            versions = r.first_parent(heads[name]) if args.first_parent else r.log_from([heads[name]])
        elif args.first_parent:
            versions = r.first_parent(r.latest())
        else:
            versions = r.log()
        if args.n > 0:
            versions = versions[: args.n]
        vs = []
        for m in versions:
            v = o.version_json(m)
            if m.id in at:
                v["branches"] = sorted(at[m.id])
            if args.first_parent and len(m.parents or []) > 1:
                v["merged_count"] = len(r.incoming(m.parents[0], m.parents[1]))
            vs.append(v)

        def text():
            for m in versions:
                tags = f" [{', '.join(sorted(at[m.id]))}]" if m.id in at else ""
                here = " <- you are here" if m.id == r.head() else ""
                out.text(f"{short(m.id)}  {m.time}  {m.author}{tags}{here}")
                for l in m.message.split("\n"):
                    out.text("    " + l)

        out.result("log", {"versions": vs}, text)
    return 0


def _file_log(args, out: o.Out) -> int:
    with Session(args, out, False, "log") as r:
        path = args.file.replace(os.sep, "/").strip("/")
        if os.path.isabs(args.file):
            path = os.path.relpath(args.file, r.root).replace(os.sep, "/")
        hist = r.file_history(path)
        if args.n > 0:
            hist = hist[: args.n]
        res = []
        for h in hist:
            e = {"version": o.version_json(h["version"]), "status": h["status"], "path": h["path"]}
            if h.get("from"):
                e["from"] = h["from"]
            res.append(e)

        def text():
            if not hist:
                out.text(f"no version changed {path}")
            for h in hist:
                m = h["version"]
                moved = f" (from {h['from']})" if h.get("from") else ""
                out.text(f"{short(m.id)}  {h['status']:9} {h['path']}{moved}  {mf.title(m.message)}")

        out.result("log", {"file": path, "history": res}, text)
    return 0


def cmd_show(args, out: o.Out) -> int:
    with Session(args, out, False, "show") as r:
        m = r.load(r.resolve(args.ref))
        changes = r.version_changes(m.id)
        res = {"version": o.version_json(m), "changes": [o.change_json(c) for c in changes]}

        def text():
            out.text(f"{short(m.id)}  {m.time}  {m.author}")
            for l in m.message.split("\n"):
                out.text("    " + l)
            for c in changes:
                moved = f" (from {c.from_}{', edited' if c.edited else ''})" if c.from_ else ""
                out.text(f"  {c.status:9} {c.path}{moved}")

        out.result("show", res, text)
    return 0


def cmd_check(args, out: o.Out) -> int:
    from ..project.inventory import inventory

    with Session(args, out, False, "check") as r:
        inv = inventory(r)

        def text():
            out.text(f"{inv.files} files, {inv.bytes} bytes ({inv.ignored} left out by the rules)")
            for st in inv.sets:
                if st.error:
                    out.text(f"  {st.path}: can't be read: {st.error}")
                    continue
                out.text(f"  {st.path}: {st.creator or 'Live ' + st.version}")
                for p in st.plugins:
                    out.text(f"      plugin {p.name} ({p.format})")
            sm = inv.samples
            out.text(f"samples: {sm.in_project} in the project, {len(sm.external)} outside it, "
                     f"{sm.pack_refs} from {len(sm.packs)} pack(s), {len(sm.missing)} missing")
            for m in sm.missing:
                out.text(f"  missing: {m}")

        out.result("check", inv.to_json(), text)
    return 0


def cmd_keep(args, out: o.Out) -> int:
    message = mf.message(*args.message)
    if not message:
        raise o.usage("usage: a message is required: acm keep -m \"back to the old mix\"")
    with Session(args, out, True, "keep") as r:
        if not r.on_older_version():
            raise R3VError("the project is already on its latest version")
        frm = r.head()
        try:
            m = r.keep_this_version(message)
        except NothingToSnapshot:  # (as the latest has it: now on the latest)
            res = {"action": "nothing-changed", "saved": None, "from": frm, "to": r.head()}
            out.result("keep", res, lambda: out.text("it is the same as the latest version: now on the latest"))
            return 0
        res = {"action": "local", "saved": o.version_json(m), "from": frm, "to": m.id}
        out.result("keep", res, lambda: out.text(f"committed {short(m.id)}  {mf.title(m.message)}: "
                                                 f"version {short(frm)} is the latest again"))
    return 0


def _branch_list(r: Repo) -> list[dict]:
    out = []
    for name, head in sorted(r.branch_heads().items()):
        b = {"key": name, "name": name, "head": head, "current": name == r.branch_name()}
        if head and r.has_snapshot(head):
            b["latest"] = o.version_json(r.header(head))
        out.append(b)
    return out


def cmd_branch(args, out: o.Out) -> int:
    op, names = args.op, args.name
    if op in ("list", "archived"):
        with Session(args, out, False, "branch") as r:
            if op == "archived":
                arch = r.archived_branches()
                out.result("branch", {"archived": arch}, lambda: [out.text(f"  {b['name']}  {short(b['head'])}")
                                                                  for b in arch] or out.text("no archived branches"))
                return 0
            bs = _branch_list(r)

            def text():
                for b in bs:
                    latest = b.get("latest")
                    title = mf.title(latest["message"]) if latest else ""
                    out.text(f"{'*' if b['current'] else ' '} {b['name']:20} {short(b['head'])}  {title}")

            out.result("branch", {"branches": bs}, text)
        return 0
    if len(names) != 1:
        raise o.usage(f"usage: acm branch {op} NAME")
    name = names[0]
    with Session(args, out, True, "branch") as r:
        if op == "new":
            if args.frm:
                guard_live(r, False, "starting a branch elsewhere rewrites the project's files")
            head = r.create_branch(name, args.frm)
            res = {"op": "new", "key": name, "name": name, "agent": False, "head": head}
            if args.frm:  # (switched as switch does)
                res["from"] = args.frm
                res["move"] = _move_json(r, r.switch_branch(name))
            out.result("branch", res, lambda: out.text(f"started branch {name} at {short(head)}; you are on it now"))
        elif op == "archive":
            r.archive_branch(name)
            out.result("branch", {"op": "archive", "key": name}, lambda: out.text(f"archived {name}"))
        elif op == "unarchive":
            r.unarchive_branch(name)
            out.result("branch", {"op": "unarchive", "key": name}, lambda: out.text(f"brought {name} back"))
        elif op == "delete":
            r.delete_branch(name)
            out.result("branch", {"op": "delete", "key": name}, lambda: out.text(f"deleted {name}"))
    return 0


def _move_json(r: Repo, sw: dict) -> dict:
    res = {"branch": r.branch_name(), "to": sw["to"], "older": r.on_older_version(), "relinked": sw["relinked"]}
    park = sw.get("park") or {}
    for k in ("parked", "restored", "waiting"):
        if park.get(k):
            res[k] = o.parked_json(park[k])
    if park.get("merged"):
        res["restored"]["merged"] = True
    return res


def _move_text(out: o.Out, res: dict) -> None:
    out.text(f"on {res['branch']}, version {short(res['to'])}")
    if res.get("parked"):
        out.text(f"  parked your changes ({res['parked']['files']} file(s)): they come back when you return")
    if res.get("restored"):
        out.text(f"  brought back the changes parked here ({res['restored']['files']} file(s))")
    if res.get("waiting"):
        out.text("  changes parked here need choices: acm parked bring " + res["waiting"]["branch"])
    for n in res["relinked"]:
        out.text("  relinked " + n)


def cmd_switch(args, out: o.Out) -> int:
    name = " ".join(args.name)
    with Session(args, out, True, "switch") as r:
        guard_live(r, args.force, "switching rewrites the project's files")
        sw = r.switch_branch(name, args.force)
        res = _move_json(r, sw)
        out.result("switch", res, lambda: _move_text(out, res))
    return 0


def cmd_goto(args, out: o.Out) -> int:
    with Session(args, out, True, "goto") as r:
        guard_live(r, args.force, "going to another version rewrites the project's files")
        m, notes, park = r.goto(args.ref, args.force)
        res = _move_json(r, {"to": m.id if args.force else r.head(), "relinked": notes, "park": park})
        out.result("goto", res, lambda: _move_text(out, res))
    return 0


def cmd_merge(args, out: o.Out) -> int:
    name = " ".join(args.name)
    message = mf.message(*args.message)
    opts = merge_options(args)
    if args.preview:
        with Session(args, out, False, "merge") as r:
            p = r.preview_merge(name)
            res = {"action": p["action"], "versions": [_wip(o.version_json(m)) for m in p["versions"]],
                   "changes": [o.change_json(c) for c in p["changes"]],
                   "conflicts": [o.conflict_json(c) for c in p["conflicts"]], "message": p["message"]}
            if p.get("same_files_as"):
                res["same_files_as"] = p["same_files_as"]

            def text():
                out.text(f"{p['action']}: {len(p['versions'])} version(s) come in")
                for c in p["changes"]:
                    out.text(f"  {c.status:9} {c.path}")
                for c in p["conflicts"]:
                    out.text(f"  ! {c}  (key {c.key})")

            out.result("merge", res, text)
        return 0
    with Session(args, out, True, "merge") as r:
        guard_live(r, args.force, "merging rewrites the project's files")
        res = r.merge_branch(name, message, opts)
        if res.get("saved"):
            res["saved"] = o.version_json(r.header(res["saved"]))

        def text():
            if res["action"] == "up-to-date":
                out.text(f"{name} has nothing new for you")
                return
            out.text(f"merged {name}: version {short(res['to'])}")
            for l in res["merged"]:
                out.text("  " + l)

        out.result("merge", res, text)
    return 0


def cmd_undo(args, out: o.Out) -> int:
    message = mf.message(*args.message)
    opts = merge_options(args)
    if args.preview:
        with Session(args, out, False, "undo") as r:
            p = r.preview_undo(args.ref)
            res = {"action": p["action"], "version": o.version_json(p["version"]),
                   "changes": [o.change_json(c) for c in p["changes"]],
                   "conflicts": [o.conflict_json(c) for c in p["conflicts"]], "message": p["message"]}

            def text():
                if p["action"] == "nothing":
                    out.text("nothing to undo: what that version changed is already gone")
                    return
                out.text(f"undoing {short(p['version'].id)} changes {len(p['changes'])} file(s)")
                for c in p["changes"]:
                    out.text(f"  {c.status:9} {c.path}")
                for c in p["conflicts"]:
                    out.text(f"  ! {c}  (key {c.key})")

            out.result("undo", res, text)
        return 0
    with Session(args, out, True, "undo") as r:
        guard_live(r, args.force, "undoing a version rewrites the project's files")
        res = r.undo_version(args.ref, message, opts)
        res["saved"] = o.version_json(r.header(res["saved"]))

        def text():
            out.text(f"undid {short(res['undone'])}: version {short(res['to'])}")
            for l in res["merged"]:
                out.text("  " + l)

        out.result("undo", res, text)
    return 0


def _wip(v: dict) -> dict:
    from ..project.branches import looks_wip

    if looks_wip(v["message"]):
        v["wip"] = True
    return v


def _place(arg: str, r: Repo) -> tuple[str, str]:
    branch, _, at = arg.partition("@")
    if at:
        at = r.resolve(at)
    return branch or r.branch_name(), at


def cmd_parked(args, out: o.Out) -> int:
    if args.op == "list":
        with Session(args, out, False, "parked") as r:
            ps = [o.parked_json(p) for p in r.parked_sets()]
            out.result("parked", {"parked": ps}, lambda: [out.text(f"  {p['branch']}"
                                                                   + (f"@{short(p['at'])}" if p.get('at') else "")
                                                                   + f"  {p['files']} file(s) since {p['since']}")
                                                          for p in ps] or out.text("nothing parked"))
        return 0
    if not args.place:
        raise o.usage(f"usage: acm parked {args.op} BRANCH[@VERSION]")
    with Session(args, out, True, "parked") as r:
        branch, at = _place(args.place, r)
        if args.op == "discard":
            r.discard_parked(branch, at)
            out.result("parked", {"op": "discard", "branch": branch, "at": at},
                       lambda: out.text(f"discarded the changes parked on {args.place}"))
            return 0
        guard_live(r, args.force, "bringing parked changes rewrites the project's files")
        notes = r.bring_parked(branch, at, merge_options(args))
        out.result("parked", {"op": "bring", "branch": branch, "at": at, "relinked": notes},
                   lambda: out.text(f"brought the changes parked on {args.place} into your files"))
    return 0


def cmd_discard(args, out: o.Out) -> int:
    with Session(args, out, not args.preview, "discard") as r:
        changes = r.status(read_only=args.preview)
        if args.paths:
            want = [p.replace(os.sep, "/").strip("/") for p in args.paths]
            changes = [c for c in changes if any(c.path == p or c.path.startswith(p + "/") or c.from_ == p
                                                 for p in want)]
        listed = [{"path": c.path, "status": c.status, **({"from": c.from_} if c.from_ else {})} for c in changes]
        if not args.preview:
            guard_live(r, args.force, "discarding rewrites the project's files")
            r.discard_changes(changes)
        verb = "would discard" if args.preview else "discarded"
        out.result("discard", {"discarded": listed, "preview": args.preview},
                   lambda: [out.text(f"{verb} {c['status']} {c['path']}") for c in listed] or out.text("nothing to discard"))
    return 0


def cmd_export(args, out: o.Out) -> int:
    args.collect = True  # (R3V's export: a project of its own, with its samples)
    return cmd_backup(args, out, "export")


def cmd_backup(args, out: o.Out, name: str = "backup") -> int:
    with Session(args, out, False, name) as r:
        id, _ = r.resolve_version_or_branch(args.ref)
        if args.collect:
            m = r.load(id)
            folder = os.path.abspath(args.out or r.export_folder(m))
            r.export(m.id, folder)
            sets = [os.path.join(folder, *f.path.split("/")) for f in m.files or [] if is_set(f.path)]
            out.result(name, {"kind": "collect", "version": m.id, "folder": folder, "files": sets},
                       lambda: out.text(f"wrote version {short(m.id)} with its samples to {folder}"))
        else:
            m, files = r.backup_sets(args.ref)
            out.result("backup", {"kind": "save", "version": m.id, "files": files},
                       lambda: [out.text(f"saved {f}") for f in files])
    return 0


def cmd_verify(args, out: o.Out) -> int:
    from ..project.verify import verify

    with Session(args, out, False, "verify") as r:
        res = verify(r)
        if res["open_problems"]:
            raise o.CLIError("verify_problems", res["summary"], details=res)
        out.result("verify", res, lambda: out.text(res["summary"]))
    return 0


def cmd_version(args, out: o.Out) -> int:
    out.result("version", {"version": VERSION, "format": mf.FORMAT, "platform": sys.platform},
               lambda: out.text(f"acm {VERSION} (R3V format {mf.FORMAT}, {sys.platform})"))
    return 0


def cmd_serve(args, out: o.Out) -> int:
    from ..server.app import serve

    serve(args.port, open_browser=args.open, idle_exit=args.idle_exit)
    return 0


COMMANDS = {
    "init": cmd_init, "status": cmd_status, "diff": cmd_diff, "commit": cmd_commit,
    "log": cmd_log, "show": cmd_show, "check": cmd_check, "keep": cmd_keep, "branch": cmd_branch,
    "switch": cmd_switch, "goto": cmd_goto, "merge": cmd_merge, "undo": cmd_undo, "parked": cmd_parked,
    "discard": cmd_discard, "export": cmd_export, "backup": cmd_backup, "verify": cmd_verify,
    "version": cmd_version, "serve": cmd_serve,
}


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
