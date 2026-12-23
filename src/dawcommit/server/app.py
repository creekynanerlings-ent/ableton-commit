"""The app's server: the web page (built from ui/ with Node) and a JSON API on
127.0.0.1, for a browser and the plugin. A FastAPI app (create_app), run by
Uvicorn (runner).

Each API route runs the matching `dcm ... --json` command in this process,
so a route answers exactly what the command line does; errors keep their
code, and the HTTP status follows it (usage 400, not_a_project 404,
merge_conflict 409, set_open_in_live 423, project_busy 503, others 500).

Only this computer can reach it: it listens on 127.0.0.1, answers only to
a Host of localhost or 127.0.0.1 (no DNS rebinding), and takes changes only
as JSON posts from its own page (no cross-site form posts). And only its
own page and plug-in can use it: every API request needs the engine's token
(header X-DCM-Token), which only this user can read (enginefile).

The answers are the command line's ``--json`` envelopes, also for errors of
the request itself (a missing field: 400 ``usage``), never FastAPI's own
error shapes. API docs (/api/docs, /api/openapi.json) only with DCM_DEV=1.
"""

from __future__ import annotations

import io
import json
import logging
import mimetypes
import os
import sys
import time
import webbrowser
from importlib import resources
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import __version__
from ..cli import main as climain
from ..platform import livecheck, opening
from ..project import R3VError, Repo
from . import backupjobs, enginefile, livehandoff, registry
from . import models as m

if TYPE_CHECKING:
    from . import runner

log = logging.getLogger("dawcommit.server")

HTTP_STATUS = {"usage": 400, "not_a_project": 404, "merge_conflict": 409, "set_open_in_live": 423,
               "project_busy": 503}

MAX_BODY = 1 << 20


def web_root() -> str:
    """The built page (ui/ built into the package's web folder)."""
    return str(resources.files("dawcommit.server") / "web")


def run_cli(args: list[str]) -> tuple[int, dict]:
    """Runs `dcm <args> --json` here; its exit status and JSON."""
    out, err = io.StringIO(), io.StringIO()
    code = climain.main([*args, "--json"], out, err)
    try:
        return code, json.loads(out.getvalue())
    except ValueError:
        return code, {"schema": 1, "ok": False, "command": args[0] if args else "",
                      "error": {"code": "error", "message": err.getvalue().strip() or "no answer", "exit": code}}


def _status_of(envelope: dict) -> int:
    """The HTTP status for a command's JSON envelope.

    Args:
        envelope: What ``dcm ... --json`` printed.

    Returns:
        200 when it went well, else the status HTTP_STATUS gives its error
        code (500 for any other).
    """
    if envelope.get("ok"):
        return 200
    return HTTP_STATUS.get(envelope.get("error", {}).get("code", ""), 500)


class API:
    """The engine's state the routes share: its port and token, the
    background backups and Live hand-offs, and when it was last asked
    something (for --idle-exit)."""

    def __init__(self, port: int = 0, handoffs: livehandoff.HandOffs | None = None, token: str = "") -> None:
        self.port = port
        self.token = token or enginefile.new_token()
        self.handoffs = handoffs or livehandoff.HandOffs(run_cli)
        self.backups = backupjobs.BackupJobs()
        self.last_request = time.monotonic()

    def busy(self) -> bool:
        """Work still running (a backup copying, Live handing a set over):
        the engine must not stop for being idle while it does."""
        return (any(j.state == "copying" for j in list(self.backups.jobs.values()))
                or any(j.state in livehandoff.ACTIVE for j in list(self.handoffs.jobs.values())))


class BadRequest(Exception):
    """A request the API can't take (a missing field, a body that isn't JSON); answered as a usage error."""
    pass


def _error(code: str, message: str, hint: str = "") -> dict:
    """An error envelope, shaped like the CLI's ``--json`` errors.

    Args:
        code: The error code.
        message: What went wrong, for people.
        hint: What to do about it, if anything.

    Returns:
        The envelope.
    """
    e = {"code": code, "message": message, "exit": 2 if code == "usage" else 1}
    if hint:
        e["hint"] = hint
    return {"schema": 1, "ok": False, "error": e}


def _names(b: dict) -> list[str]:
    """The ``dcm branch`` name and ``--from`` arguments from a body.

    Args:
        b: The JSON body: optional name and from.

    Returns:
        The arguments (empty when neither is given).
    """
    out = [str(b["name"])] if b.get("name") else []
    if b.get("from"):
        out += ["--from", str(b["from"])]
    return out


def _force(b: dict) -> list[str]:
    """``--force`` when the body asks for it, else nothing."""
    return ["--force"] if b.get("force") else []


def _resolutions(b: dict) -> list[str]:
    """The ``--strategy`` and ``--resolve`` arguments from a body.

    Args:
        b: The JSON body: optional strategy, and resolve (conflict key to choice).

    Returns:
        The arguments.
    """
    out = []
    if b.get("strategy"):
        out += ["--strategy", str(b["strategy"])]
    for k, v in (b.get("resolve") or {}).items():
        out += ["--resolve", f"{k}={v}"]
    return out


def _project(path: str) -> str:
    """A project on the list (the API only works on listed projects)."""
    if not path:
        raise BadRequest("project is missing")
    p = os.path.abspath(path)
    if p not in registry.listed_paths():
        raise BadRequest(f"{p} is not on the list of projects: add it first")
    return p


def _live_project(path: str) -> bool:
    """Whether a folder is an Ableton Live project: an ``Ableton Project Info``
    folder or a Live Set at its top level. The app tracks only those, so a
    caller can't have it take on (and then open files in) any folder.

    Args:
        path: The folder.

    Returns:
        True for a Live project folder.
    """
    if os.path.isdir(os.path.join(path, "Ableton Project Info")):
        return True
    try:
        return any(n.lower().endswith(".als") and os.path.isfile(os.path.join(path, n)) for n in os.listdir(path))
    except OSError:
        return False


def _show_folder(path: str) -> None:  # pragma: no cover - opens a window
    """Shows a folder in Finder or Explorer."""
    opening.show_folder(path)


def _open_url(url: str) -> None:  # pragma: no cover - opens a window
    """Opens a URL in the default browser."""
    webbrowser.open(url)


def _open_with_system(path: str) -> None:  # pragma: no cover - opens a window
    """Opens a file or folder with the program the system uses for it (Live for a .als)."""
    opening.open_path(path)


# --- answers ---


def _answer(status: int, envelope: Any) -> Response:
    """A JSON answer, not cached, written as the server always wrote it.

    Args:
        status: The HTTP status.
        envelope: The JSON to send.

    Returns:
        The response.
    """
    data = json.dumps(envelope, ensure_ascii=False).encode()
    return Response(data, status_code=int(status), media_type="application/json; charset=utf-8",
                    headers={"Cache-Control": "no-store"})


def _ok(result: Any) -> Response:
    """A 200 answer with result."""
    return _answer(200, {"ok": True, "result": result})


def _ran(envelope: dict) -> Response:
    """The answer for a command's envelope, its status following its error code."""
    return _answer(_status_of(envelope), envelope)


def _cli(project: str, *args: str) -> Response:
    """Runs ``dcm -C <project> <args> --json`` and answers what it printed."""
    _, env = run_cli(["-C", project, *args])
    return _ran(env)


def _validation_message(errors: list[dict]) -> str:
    """Says what's wrong with a request in the words the server used before
    it checked types ("message is missing", "not JSON", ...).

    Args:
        errors: FastAPI's list of validation errors.

    Returns:
        The message for the first one.
    """
    if not errors:
        return "bad request"
    e = errors[0]
    kind = e.get("type", "")
    loc = [str(x) for x in e.get("loc", ()) if x not in ("body", "query")]
    if kind == "json_invalid":
        return "not JSON"
    if not loc:
        return "a JSON object is expected"
    name = ".".join(loc)
    if kind in ("missing", "string_too_short"):
        return f"{name} is missing"
    return f"{name}: {str(e.get('msg', 'not valid')).lower()}"


# --- the app ---


def engine(request: Request) -> API:
    """The engine's state, for a route (a FastAPI dependency)."""
    return request.app.state.api


Engine = Annotated[API, Depends(engine)]


def create_app(api: API) -> FastAPI:
    """The app's FastAPI application: the checks every request goes
    through, the API's routes and the page.

    Args:
        api: The engine's state.

    Returns:
        The application.
    """
    dev = bool(os.environ.get("DCM_DEV"))
    app = FastAPI(title="DAW Commit engine", version=__version__,
                  docs_url="/api/docs" if dev else None, redoc_url=None,
                  openapi_url="/api/openapi.json" if dev else None)
    app.state.api = api

    @app.middleware("http")
    async def checks(request: Request, call_next):
        """Only this computer's own address; only GETs outside /api/; the
        token for the API; posts only as JSON from the app's own page, and
        not too big."""
        api.last_request = time.monotonic()  # (for --idle-exit)
        host = (request.headers.get("host") or "").lower()
        if host not in (f"127.0.0.1:{api.port}", f"localhost:{api.port}"):
            return _answer(403, _error("forbidden", "only this computer's own address"))
        path, method = request.url.path, request.method
        if not path.startswith("/api/"):
            if method != "GET":
                return _answer(405, _error("usage", "method not allowed"))
            return await call_next(request)
        if path != "/api/hello" and not enginefile.same(request.headers.get(enginefile.HEADER) or "", api.token):
            return _answer(403, _error("forbidden", "the request has no valid token",
                                       hint="open the page from the plug-in, or with dcm serve --open"))
        if method == "POST":
            origin = request.headers.get("origin")  # (none: not from a page, e.g. curl)
            own = (f"http://127.0.0.1:{api.port}", f"http://localhost:{api.port}")
            if (origin is not None and origin.lower() not in own) or \
                    not (request.headers.get("content-type") or "").startswith("application/json"):
                return _answer(403, _error("forbidden", "posts come as JSON from the app's page"))
            size = request.headers.get("content-length")
            if size is None or not size.isdigit():
                return _answer(400, _error("usage", "a post needs its Content-Length"))
            if int(size) > MAX_BODY:
                return _answer(400, _error("usage", "request too big"))
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> Response:
        """A field missing or of the wrong kind, or a body that isn't a JSON object: 400 usage."""
        return _answer(400, _error("usage", _validation_message(list(exc.errors()))))

    @app.exception_handler(BadRequest)
    async def bad(request: Request, exc: BadRequest) -> Response:
        """A request the API can't take: 400 usage."""
        return _answer(400, _error("usage", str(exc)))

    @app.exception_handler(StarletteHTTPException)
    async def no_route(request: Request, exc: StarletteHTTPException) -> Response:
        """No such route (or not with that method): 404 usage, as before."""
        if exc.status_code in (404, 405):
            return _answer(404, _error("usage", f"no route {request.method} {request.url.path}"))
        return _answer(exc.status_code, _error("error", str(exc.detail)))

    @app.exception_handler(Exception)
    async def crashed(request: Request, exc: Exception) -> Response:  # pragma: no cover - a bug
        """A bug: say it, and keep serving."""
        log.exception("error answering %s %s", request.method, request.url.path)
        return _answer(500, _error("error", f"{type(exc).__name__}: {exc}"))

    # --- the engine, the list of projects, Live ---

    @app.get("/api/hello")
    def hello(api: Engine, nonce: str = "") -> Response:
        """Proves this is the engine engine.json names, without the caller
        sending the token (enginefile.proof). The only route that needs no
        token. nonce: 16 to 128 lowercase hex digits."""
        if not 16 <= len(nonce) <= 128 or any(c not in "0123456789abcdef" for c in nonce):
            return _answer(400, _error("usage", "nonce: 16 to 128 lowercase hex digits"))
        return _ok({"proof": enginefile.proof(api.token, nonce), "version": __version__})

    @app.get("/api/version")
    def version() -> Response:
        """This program's version and platform."""
        return _ok({"version": __version__, "platform": sys.platform})

    @app.get("/api/projects")
    def projects() -> Response:
        """The projects listed in the app, with their state."""
        return _ok({"projects": registry.listed()})

    @app.post("/api/projects")
    def add_project(body: m.AddProject) -> Response:
        """Adds a Live project folder to the list; init: start tracking it too."""
        path = os.path.abspath(os.path.expanduser(body.path))
        if not os.path.isdir(path):
            return _answer(400, _error("usage", f"{path} is not a folder"))
        if not _live_project(path):
            return _answer(400, _error("usage", f"{path} isn't an Ableton Live project: it has no Live Set",
                                       hint="choose the project folder: the one with your .als and Ableton Project Info"))
        if body.init and not os.path.isdir(os.path.join(path, ".r3v")):
            _, env = run_cli(["-C", path, "init"])
            if not env.get("ok"):
                return _ran(env)
        if not os.path.isdir(os.path.join(path, ".r3v")):
            return _answer(404, _error("not_a_project", f"{path} isn't tracked yet: add it with init",
                                       hint="tick “start tracking it” to run dcm init there"))
        registry.add(path)
        return _ok({"projects": registry.listed()})

    @app.post("/api/projects/remove")
    def remove_project(body: m.RemoveProject) -> Response:
        """Takes a project off the app's list (its versions stay)."""
        registry.remove(body.path)
        return _ok({"projects": registry.listed()})

    @app.get("/api/live")
    def live(project: str = "") -> Response:
        """Whether Live runs, and which set of the project it has open ("?": it can't tell)."""
        res: dict[str, Any] = {"running": livecheck.running()}
        if project:
            res["open_set"] = livecheck.open_set(_project(project))
        return _ok(res)

    @app.get("/api/current")
    def current() -> Response:
        """The listed project whose set Live has open ("" when none, or when
        Live's windows can't be read)."""
        found = ""
        if livecheck.running():
            for p in registry.listed():
                if not p["missing"] and livecheck.open_set(p["path"]) not in ("", "?"):
                    found = p["path"]
        return _ok({"project": found})

    @app.post("/api/open-app")
    def open_app(api: Engine, body: m.OpenApp) -> Response:
        """Shows the whole app in the browser (with the token after '#')."""
        query = "view=app"
        if body.tab in ("changes", "history", "branches"):
            query += "&tab=" + body.tab
        url = enginefile.page_url(api.port, api.token, query)
        _open_url(url)
        return _ok({"opened": url.split("#")[0]})

    @app.post("/api/open")
    def open_file(body: m.Open) -> Response:
        """Opens a set (in Live), or shows a folder, from the project, or a
        backup copy next to it. Nothing else: opening any other file would
        run whatever the system runs it with."""
        root = _project(body.project)
        rel = body.path
        target = os.path.realpath(os.path.join(root, *rel.split("/"))) if rel else root
        if body.absolute:  # an exported copy next to the project, or a set in it
            target = os.path.realpath(body.absolute)
            beside = os.path.dirname(os.path.realpath(root))
            copy = target if os.path.isdir(target) else os.path.dirname(target)
            if os.path.dirname(copy) != beside or (copy != target and not target.lower().endswith(".als")):
                return _answer(400, _error("usage", "only a copy next to the project, or a set in it, can be opened"))
        elif not (target == os.path.realpath(root) or target.startswith(os.path.realpath(root) + os.sep)):
            return _answer(400, _error("usage", "that is outside the project"))
        if not os.path.exists(target):
            return _answer(404, _error("error", f"{rel or target} isn't there"))
        if os.path.isdir(target) and not opening.is_package(target):
            _show_folder(target)
        elif os.path.isfile(target) and target.lower().endswith(".als"):
            _open_with_system(target)
        else:
            return _answer(400, _error("usage", "only a Live Set or a folder can be opened"))
        return _ok({"opened": target})

    # --- reading a project (each runs the matching dcm command) ---

    @app.get("/api/status")
    def status(project: str = "") -> Response:
        """dcm status: what changed since the last version."""
        return _cli(_project(project), "status")

    @app.get("/api/log")
    def log_(project: str = "", n: int | None = None, all: bool = False, branch: str = "") -> Response:
        """dcm log: the versions (n: how many; all: of every branch; or of one branch)."""
        args = ["log", *(["-n", str(n)] if n else []), *(["--all"] if all else []), *([branch] if branch else [])]
        return _cli(_project(project), *args)

    @app.get("/api/branches")
    def branches(project: str = "") -> Response:
        """dcm branch: the branches."""
        return _cli(_project(project), "branch")

    @app.get("/api/diff")
    def diff(project: str = "", from_: str = Query("", alias="from"), to: str = "") -> Response:
        """dcm diff: what changed between two versions (or since the last one)."""
        args = ["diff", *(["--from", from_] if from_ else []), *(["--to", to] if to else [])]
        return _cli(_project(project), *args)

    @app.get("/api/merge/preview")
    def merge_preview(project: str = "", branch: str = Query(min_length=1)) -> Response:
        """dcm merge --preview: what bringing a branch in would do."""
        return _cli(_project(project), "merge", branch, "--preview")

    @app.get("/api/undo/preview")
    def undo_preview(project: str = "", ref: str = Query(min_length=1)) -> Response:
        """dcm undo --preview: what taking back a version would do."""
        return _cli(_project(project), "undo", ref, "--preview")

    @app.get("/api/show")
    def show(project: str = "", ref: str = Query(min_length=1)) -> Response:
        """dcm show: one version and what it changed."""
        return _cli(_project(project), "show", ref)

    @app.get("/api/file-history")
    def file_history(project: str = "", file: str = Query(min_length=1)) -> Response:
        """dcm log --file: the versions that changed one file."""
        return _cli(_project(project), "log", "--file", file)

    @app.get("/api/check")
    def check(project: str = "") -> Response:
        """dcm check: the project check (missing samples, files outside it, sizes)."""
        return _cli(_project(project), "check")

    # --- changing a project ---

    @app.post("/api/commit")
    def commit(body: m.Commit) -> Response:
        """dcm commit: a new version, with its message (and more lines) and paths."""
        project = _project(body.project)
        msgs = [x for x in (body.message, body.details) if x.strip()]
        if not msgs:
            raise BadRequest("a message is required")
        args = ["commit"]
        for x in msgs:
            args += ["-m", x]
        return _cli(project, *args, *body.paths)

    @app.post("/api/branch")
    def branch(body: m.BranchOp) -> Response:
        """dcm branch new|archive: a new branch, or one archived."""
        project = _project(body.project)
        return _cli(project, "branch", body.op, *_names(body.model_dump(by_alias=True)))

    @app.post("/api/switch")
    def switch(body: m.Switch) -> Response:
        """dcm switch: to another branch."""
        project = _project(body.project)
        return _cli(project, "switch", body.branch, *_force(body.model_dump()))

    @app.post("/api/goto")
    def goto(body: m.Goto) -> Response:
        """dcm goto: to another version."""
        project = _project(body.project)
        return _cli(project, "goto", body.ref, *_force(body.model_dump()))

    @app.post("/api/merge")
    def merge(body: m.Merge) -> Response:
        """dcm merge: brings a branch in."""
        project = _project(body.project)
        b = body.model_dump()
        return _cli(project, "merge", body.branch, *(["-m", body.message] if body.message else []),
                    *_resolutions(b), *_force(b))

    @app.post("/api/undo")
    def undo(body: m.Undo) -> Response:
        """dcm undo: a new version that takes back what one version changed."""
        project = _project(body.project)
        b = body.model_dump()
        return _cli(project, "undo", body.ref, *(["-m", body.message] if body.message else []),
                    *_resolutions(b), *_force(b))

    @app.post("/api/parked")
    def parked(body: m.Parked) -> Response:
        """dcm parked bring|discard: the changes parked at a place."""
        project = _project(body.project)
        return _cli(project, "parked", body.op, body.place, *_resolutions(body.model_dump()))

    @app.post("/api/discard")
    def discard(body: m.Discard) -> Response:
        """dcm discard: throws away changes (to some paths, or all)."""
        project = _project(body.project)
        return _cli(project, "discard", *body.paths, *_force(body.model_dump()))

    @app.post("/api/keep")
    def keep(body: m.Keep) -> Response:
        """dcm keep: on an older version, makes it the latest (a new version)."""
        project = _project(body.project)
        return _cli(project, "keep", "-m", body.message)

    # --- while Live has the set open (from the plug-in) ---

    @app.post("/api/live-action")
    def live_action(api: Engine, body: m.LiveAction) -> Response:
        """Has Live close the project's set, runs the action, and opens the
        set again (livehandoff). Answers at once (202); the page follows it
        with GET /api/live-action."""
        project = _project(body.project)
        try:
            job = api.handoffs.start(project, body.action, body.model_dump())
        except livehandoff.HandOffError as e:
            return _answer(HTTP_STATUS.get(e.code, 400), _error(e.code, str(e)))
        return _answer(202, {"ok": True, "result": job.public()})

    @app.get("/api/live-action")
    def live_action_state(api: Engine, project: str = "", seen: bool = False) -> Response:
        """The project's hand-off: running, or its outcome until the page
        says it showed it (seen). null when there is none to show."""
        p = _project(project)
        if seen:
            api.handoffs.seen(p)
        job = api.handoffs.get(p)
        return _ok(None if job is None or job.seen else job.public())

    @app.post("/api/live-action/stop")
    def live_action_stop(api: Engine, body: m.ProjectBody) -> Response:
        """Stops a hand-off still waiting for Live to close the set."""
        return _ok({"stopped": api.handoffs.stop(_project(body.project))})

    # --- backups ---

    @app.post("/api/backup")
    def backup(api: Engine, body: m.Backup) -> Response:
        """Just the set: written now (dcm backup). With every sample
        collected in: started in the background (202); the page follows it
        with GET /api/backup/job."""
        project = _project(body.project)
        if not body.collect:
            return _cli(project, "backup", body.ref)
        try:
            job = api.backups.start(project, body.ref)
        except RuntimeError as e:
            return _answer(409, _error("busy", str(e)))
        return _answer(202, {"ok": True, "result": job.public()})

    @app.get("/api/backup/size")
    def backup_size(project: str = "", ref: str = "") -> Response:
        """How much a backup with every sample copies, and the room there is."""
        p = _project(project)
        if not ref:
            raise BadRequest("ref is missing")
        try:
            return _ok(Repo.open(p).export_size(ref))
        except R3VError as e:
            return _answer(404, _error("error", str(e)))

    @app.get("/api/backup/job")
    def backup_job(api: Engine, project: str = "", seen: bool = False) -> Response:
        """The project's backup copy, while it runs or until its result is seen."""
        p = _project(project)
        if seen:
            api.backups.seen(p)
        job = api.backups.get(p)
        return _ok(None if job is None or job.seen else job.public())

    @app.post("/api/backup/stop")
    def backup_stop(api: Engine, body: m.ProjectBody) -> Response:
        """Stops the project's backup copy and removes what it had made."""
        return _ok({"stopped": api.backups.stop(_project(body.project))})

    # --- the page ---

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str) -> Response:
        """A file of the built page; unknown paths get index.html (the page
        handles its own views)."""
        if path == "api" or path.startswith("api/"):
            raise StarletteHTTPException(404)
        return _static(path)

    return app


def _static(path: str) -> Response:
    """A file of the built page, ``index.html`` for anything it doesn't have.

    Args:
        path: The URL's path, without its first ``/``.

    Returns:
        The response.
    """
    root = os.path.realpath(web_root())
    rel = path.lstrip("/") or "index.html"
    target = os.path.realpath(os.path.join(root, *rel.split("/")))
    if not target.startswith(root + os.sep) or not os.path.isfile(target):
        target = os.path.join(root, "index.html")  # the page handles its own views
    if not os.path.isfile(target):
        data = (b"<!doctype html><meta charset=utf-8><title>DAW Commit</title>"
                b"<p>The page isn't built: <code>cd ui && npm install && npm run build</code></p>")
        ctype = "text/html; charset=utf-8"
    else:
        with open(target, "rb") as f:
            data = f.read()
        ctype = mimetypes.guess_type(target)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
            ctype += "; charset=utf-8"
    return Response(data, media_type=ctype, headers={"Cache-Control": "no-cache"})


# --- running it (runner) ---


def make_server(port: int = 8765, idle_exit: float = 0, token: str = "") -> runner.EngineServer:
    """The server on 127.0.0.1:port (see runner.make_server)."""
    from .runner import make_server as make

    return make(port, idle_exit, token)


def serve(port: int = 8765, open_browser: bool = False, idle_exit: float = 0) -> None:  # pragma: no cover
    """Runs the app's server until stopped (see runner.serve)."""
    from .runner import serve as run

    run(port, open_browser, idle_exit)
