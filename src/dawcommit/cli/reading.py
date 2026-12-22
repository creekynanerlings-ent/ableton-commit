"""The commands that read: status, diff, log, show, check, verify."""

from __future__ import annotations

import os
from typing import Any

from ..diff.textdiff import hunks as text_hunks
from ..diff.textdiff import split as text_split
from ..project import Repo
from ..project.repo import is_set
from ..store import manifest as mf
from ..store.manifest import short
from . import output as o
from .session import Session


def _status_result(r: Repo, changes) -> dict:
    """The JSON result of ``dcm status``.

    Args:
        r: The repository.
        changes: The changes since the version the project is on.

    Returns:
        The project, branch, version, the changes, files in use and parked
        changes.
    """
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
    """``dcm status``: what changed since the version the project is on.

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).
    """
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
    """``dcm diff``: what changed in each file, since the last version or between two.

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).
    """
    from ..project.merging import file_changes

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

        # A file's content after the change: stored, or in the project folder.
        def content(path: str) -> bytes:
            if path in new:
                return r.read_object(new[path].hash) if new[path].hash else (r.working_content(new[path]) or b"")
            return r.working_content(mf.FileEntry(path, "", 0)) or b""

        files = []
        for c in changes:
            if args.paths and not any(c.path == p or c.path.startswith(p.rstrip("/") + "/") for p in args.paths):
                continue
            f: dict[str, Any] = {"path": c.path, "status": c.status}
            if c.from_:
                f["from"] = c.from_
            f["kind"] = r.rules().kind(c.path)
            src = c.from_ or c.path  # a moved file is compared with where it was
            old_hash = old[src].hash if src in old else ""
            if is_set(c.path):
                d = c.set_diff
                if d is None and old_hash and c.status != "deleted":  # status gave no set diff (two versions): made here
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
                    hs = text_hunks(text_split(tb), text_split(ta), 3)  # 3 lines of context around each change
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
    """Bytes as text, when they look like a text file.

    Args:
        b: A file's content.

    Returns:
        The text, or None for binary content, over 1 MiB, or not UTF-8.
    """
    if b"\0" in b or len(b) > 1 << 20:
        return None
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return None


def not_connected() -> dict:
    """The warning that the project is on no team, so its versions stay on this computer."""
    return {"code": "not_connected", "reason": "the project is on no team: its versions stay on this computer"}


def cmd_log(args, out: o.Out) -> int:
    """``dcm log``: the versions, newest first (of a branch, all branches, or one file).

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).
    """
    if args.file:
        return _file_log(args, out)
    with Session(args, out, False, "log") as r:
        heads = r.branch_heads()
        at: dict[str, list[str]] = {}  # version id -> the branches whose latest it is
        for name, h in heads.items():
            if h:
                at.setdefault(h, []).append(name)
        if args.all:
            versions = r.log_from(list(heads.values()) + [r.head()])  # every branch, and the older version the project may be on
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
            ps = m.parents or []
            if args.first_parent and len(ps) > 1:
                v["merged_count"] = len(r.incoming(ps[0], ps[1]))  # a merge, listed alone: how many versions it brought in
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
    """``dcm log --file``: the versions that added, changed, moved or deleted one file.

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).
    """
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
    """``dcm show``: what a version changed, file by file.

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).
    """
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
    """``dcm check``: the project check (its sets, their plugins, and where the samples are).

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).
    """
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


def cmd_verify(args, out: o.Out) -> int:
    """``dcm verify``: checks the history kept on this computer.

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).

    Raises:
        CLIError: The check found problems.
    """
    from ..project.verify import verify

    with Session(args, out, False, "verify") as r:
        res = verify(r)
        if res["open_problems"]:
            raise o.CLIError("verify_problems", res["summary"], details=res)
        out.result("verify", res, lambda: out.text(res["summary"]))
    return 0
