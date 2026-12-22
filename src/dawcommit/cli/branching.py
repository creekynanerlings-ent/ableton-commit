"""Branches and moving between versions: branch, switch, goto, merge, undo,
parked, discard."""

from __future__ import annotations

import os

from ..project import Repo
from ..store import manifest as mf
from ..store.manifest import short
from . import output as o
from .session import Session, guard_live, merge_options


def _branch_list(r: Repo) -> list[dict]:
    """The project's branches as JSON, by name.

    Args:
        r: The repository.

    Returns:
        One object per branch: name, head, whether it's current, and its
        latest version when that's on this computer.
    """
    out = []
    for name, head in sorted(r.branch_heads().items()):
        b = {"key": name, "name": name, "head": head, "current": name == r.branch_name()}
        if head and r.has_snapshot(head):
            b["latest"] = o.version_json(r.header(head))
        out.append(b)
    return out


def cmd_branch(args, out: o.Out) -> int:
    """``dcm branch``: lists, starts, archives, unarchives or deletes branches.

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).
    """
    op, names = args.op, args.name
    if op in ("list", "archived"):
        with Session(args, out, False, "branch") as r:
            if op == "archived":
                arch = r.archived_branches()
                out.result("branch", {"archived": arch},
                           lambda: out.lines([f"  {b['name']}  {short(b['head'])}" for b in arch], "no archived branches"))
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
        raise o.usage(f"usage: dcm branch {op} NAME")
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
    """The JSON result of a switch or goto.

    Args:
        r: The repository, after the move.
        sw: What the move returned: the version it went to, sets relinked, and
            the changes parked, restored or still waiting.

    Returns:
        The result.
    """
    res = {"branch": r.branch_name(), "to": sw["to"], "older": r.on_older_version(), "relinked": sw["relinked"]}
    park = sw.get("park") or {}
    for k in ("parked", "restored", "waiting"):
        if park.get(k):
            res[k] = o.parked_json(park[k])
    if park.get("merged"):
        res["restored"]["merged"] = True
    return res


def _move_text(out: o.Out, res: dict) -> None:
    """Prints the result of a switch or goto as text.

    Args:
        out: Where it goes.
        res: The result, from ``_move_json``.
    """
    out.text(f"on {res['branch']}, version {short(res['to'])}")
    if res.get("parked"):
        out.text(f"  parked your changes ({res['parked']['files']} file(s)): they come back when you return")
    if res.get("restored"):
        out.text(f"  brought back the changes parked here ({res['restored']['files']} file(s))")
    if res.get("waiting"):
        out.text("  changes parked here need choices: dcm parked bring " + res["waiting"]["branch"])
    for n in res["relinked"]:
        out.text("  relinked " + n)


def cmd_switch(args, out: o.Out) -> int:
    """``dcm switch``: moves the project to another branch, parking unsaved changes.

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).
    """
    name = " ".join(args.name)
    with Session(args, out, True, "switch") as r:
        guard_live(r, args.force, "switching rewrites the project's files")
        sw = r.switch_branch(name, args.force)
        res = _move_json(r, sw)
        out.result("switch", res, lambda: _move_text(out, res))
    return 0


def cmd_goto(args, out: o.Out) -> int:
    """``dcm goto``: puts the project as a version was, parking unsaved changes.

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).
    """
    with Session(args, out, True, "goto") as r:
        guard_live(r, args.force, "going to another version rewrites the project's files")
        m, notes, park = r.goto(args.ref, args.force)
        res = _move_json(r, {"to": m.id if args.force else r.head(), "relinked": notes, "park": park})
        out.result("goto", res, lambda: _move_text(out, res))
    return 0


def cmd_merge(args, out: o.Out) -> int:
    """``dcm merge``: merges another branch into this one (or with ``--preview``, says what it would do).

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).
    """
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
    """``dcm undo``: saves a new version that takes back what one version changed (or previews it).

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).
    """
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
    """Marks a version's JSON as work in progress when its message looks like one.

    Args:
        v: The version's JSON; changed in place.

    Returns:
        The same object.
    """
    from ..project.branches import looks_wip

    if looks_wip(v["message"]):
        v["wip"] = True
    return v


def _place(arg: str, r: Repo) -> tuple[str, str]:
    """Where parked changes are, from ``BRANCH[@VERSION]``.

    Args:
        arg: The place as typed; an empty branch means the current one.
        r: The repository, to resolve the version.

    Returns:
        The branch and the version's id ("" for the branch's latest).
    """
    branch, _, at = arg.partition("@")
    if at:
        at = r.resolve(at)
    return branch or r.branch_name(), at


def cmd_parked(args, out: o.Out) -> int:
    """``dcm parked``: lists parked changes, or brings back or discards those of one place.

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).
    """
    if args.op == "list":
        with Session(args, out, False, "parked") as r:
            ps = [o.parked_json(p) for p in r.parked_sets()]
            out.result("parked", {"parked": ps},
                       lambda: out.lines([f"  {p['branch']}" + (f"@{short(p['at'])}" if p.get("at") else "")
                                          + f"  {p['files']} file(s) since {p['since']}" for p in ps], "nothing parked"))
        return 0
    if not args.place:
        raise o.usage(f"usage: dcm parked {args.op} BRANCH[@VERSION]")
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
    """``dcm discard``: throws away the changes (or those under the paths named), or previews it.

    Args:
        args: The parsed command line.
        out: Where the result goes (text, or one JSON object with --json).

    Returns:
        The exit status (0).
    """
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
                   lambda: out.lines([f"{verb} {c['status']} {c['path']}" for c in listed], "nothing to discard"))
    return 0
