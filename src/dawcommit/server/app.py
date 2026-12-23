"""The app's server: the web page (built from ui/ with Node) and a JSON API on
127.0.0.1, for a browser and the plugin.

Each API route runs the matching `dcm ... --json` command in this process,
so a route answers exactly what the command line does; errors keep their
code, and the HTTP status follows it (usage 400, not_a_project 404,
merge_conflict 409, set_open_in_live 423, project_busy 503, others 500).

Only this computer can reach it: it listens on 127.0.0.1, answers only to
a Host of localhost or 127.0.0.1 (no DNS rebinding), and takes changes only
as JSON posts from its own page (no cross-site form posts). And only its
own page and plug-in can use it: every API request needs the engine's token
(header X-DCM-Token), which only this user can read (enginefile).
"""

from __future__ import annotations

import io
import json
import mimetypes
import os
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import parse_qs, urlparse

from .. import __version__
from ..cli import main as climain
from ..platform import livecheck, opening
from ..project import R3VError, Repo
from . import backupjobs, enginefile, livehandoff, registry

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
    """The routes: (method, path) -> function(query, body) -> (status, JSON)."""

    def __init__(self, port: int = 0, handoffs: livehandoff.HandOffs | None = None, token: str = "") -> None:
        self.port = port
        self.token = token or enginefile.new_token()
        self.handoffs = handoffs or livehandoff.HandOffs(run_cli)
        self.backups = backupjobs.BackupJobs()
        self.routes = {
            ("GET", "/api/hello"): self.hello,
            ("GET", "/api/version"): self.version,
            ("GET", "/api/projects"): self.projects,
            ("POST", "/api/projects"): self.add_project,
            ("POST", "/api/projects/remove"): self.remove_project,
            ("GET", "/api/live"): self.live,
            ("GET", "/api/current"): self.current,
            ("POST", "/api/open-app"): self.open_app,
            ("GET", "/api/status"): self.cmd(lambda q, b: ["status"]),
            ("GET", "/api/log"): self.cmd(lambda q, b: ["log", *(["-n", q["n"]] if q.get("n") else []),
                                                         *(["--all"] if q.get("all") else []),
                                                         *([q["branch"]] if q.get("branch") else [])]),
            ("GET", "/api/branches"): self.cmd(lambda q, b: ["branch"]),
            ("GET", "/api/diff"): self.cmd(lambda q, b: ["diff", *(["--from", q["from"]] if q.get("from") else []),
                                                          *(["--to", q["to"]] if q.get("to") else [])]),
            ("GET", "/api/merge/preview"): self.cmd(lambda q, b: ["merge", _need(q, "branch"), "--preview"]),
            ("GET", "/api/undo/preview"): self.cmd(lambda q, b: ["undo", _need(q, "ref"), "--preview"]),
            ("POST", "/api/commit"): self.cmd(self._commit),
            ("POST", "/api/branch"): self.cmd(lambda q, b: ["branch", _need(b, "op"), *_names(b)]),
            ("POST", "/api/switch"): self.cmd(lambda q, b: ["switch", _need(b, "branch"), *_force(b)]),
            ("POST", "/api/goto"): self.cmd(lambda q, b: ["goto", _need(b, "ref"), *_force(b)]),
            ("POST", "/api/merge"): self.cmd(self._merge),
            ("POST", "/api/undo"): self.cmd(self._undo),
            ("POST", "/api/parked"): self.cmd(lambda q, b: ["parked", _need(b, "op"), _need(b, "place"),
                                                           *_resolutions(b)]),
            ("POST", "/api/discard"): self.cmd(lambda q, b: ["discard", *[str(p) for p in b.get("paths", [])],
                                                            *_force(b)]),
            ("GET", "/api/show"): self.cmd(lambda q, b: ["show", _need(q, "ref")]),
            ("GET", "/api/file-history"): self.cmd(lambda q, b: ["log", "--file", _need(q, "file")]),
            ("GET", "/api/check"): self.cmd(lambda q, b: ["check"]),
            ("POST", "/api/keep"): self.cmd(lambda q, b: ["keep", "-m", _need(b, "message")]),
            ("POST", "/api/backup"): self.backup,
            ("GET", "/api/backup/size"): self.backup_size,
            ("GET", "/api/backup/job"): self.backup_job,
            ("POST", "/api/backup/stop"): self.backup_stop,
            ("POST", "/api/open"): self.open_file,
            ("POST", "/api/live-action"): self.live_action,
            ("GET", "/api/live-action"): self.live_action_state,
            ("POST", "/api/live-action/stop"): self.live_action_stop,
        }

    # --- routes ---

    def hello(self, q, b):
        """GET /api/hello?nonce=...: proves this is the engine named in
        engine.json, without the caller sending the token (enginefile.proof).
        The only route that needs no token.

        Args:
            q: The query string's values (``nonce``: 16 to 128 hex digits).
            b: The JSON body.

        Returns:
            The HTTP status and the JSON envelope.
        """
        nonce = str(q.get("nonce", ""))
        if not 16 <= len(nonce) <= 128 or any(c not in "0123456789abcdef" for c in nonce):
            return 400, _error("usage", "nonce: 16 to 128 lowercase hex digits")
        return 200, {"ok": True, "result": {"proof": enginefile.proof(self.token, nonce), "version": __version__}}

    def version(self, q, b):
        """GET /api/version: this program's version and platform.

        Args:
            q: The query string's values.
            b: The JSON body.

        Returns:
            The HTTP status and the JSON envelope.
        """
        return 200, {"ok": True, "result": {"version": __version__, "platform": sys.platform}}

    def projects(self, q, b):
        """GET /api/projects: the projects listed in the app, with their state.

        Args:
            q: The query string's values.
            b: The JSON body.

        Returns:
            The HTTP status and the JSON envelope.
        """
        return 200, {"ok": True, "result": {"projects": registry.listed()}}

    def add_project(self, q, b):
        """Adds a project folder to the list; init: start tracking it too."""
        path = os.path.abspath(os.path.expanduser(_need(b, "path")))
        if not os.path.isdir(path):
            return 400, _error("usage", f"{path} is not a folder")
        if not _live_project(path):
            return 400, _error("usage", f"{path} isn't an Ableton Live project: it has no Live Set",
                               hint="choose the project folder: the one with your .als and Ableton Project Info")
        if b.get("init") and not os.path.isdir(os.path.join(path, ".r3v")):
            code, env = run_cli(["-C", path, "init"])
            if not env.get("ok"):
                return _status_of(env), env
        if not os.path.isdir(os.path.join(path, ".r3v")):
            return 404, _error("not_a_project", f"{path} isn't tracked yet: add it with init",
                               hint="tick “start tracking it” to run dcm init there")
        registry.add(path)
        return 200, {"ok": True, "result": {"projects": registry.listed()}}

    def remove_project(self, q, b):
        """POST /api/projects/remove: takes a project off the app's list (its versions stay).

        Args:
            q: The query string's values.
            b: The JSON body.

        Returns:
            The HTTP status and the JSON envelope.
        """
        registry.remove(_need(b, "path"))
        return 200, {"ok": True, "result": {"projects": registry.listed()}}

    def live(self, q, b):
        """Whether Live runs, and which set of the project it has open ("?":
        it can't tell)."""
        res = {"running": livecheck.running()}
        project = q.get("project")
        if project:
            res["open_set"] = livecheck.open_set(_project(project))
        return 200, {"ok": True, "result": res}

    def current(self, q, b):
        """The listed project whose set Live has open ("" when none, or when
        Live's windows can't be read)."""
        found = ""
        if livecheck.running():
            for p in registry.listed():
                if not p["missing"] and livecheck.open_set(p["path"]) not in ("", "?"):
                    found = p["path"]
                    break
        return 200, {"ok": True, "result": {"project": found}}

    def open_app(self, q, b):
        """Shows the whole app in the browser (from the device, whose own web
        view can't open windows)."""
        query = "view=app"
        tab = str(b.get("tab", ""))
        if tab in ("changes", "history", "branches"):
            query += "&tab=" + tab
        url = enginefile.page_url(self.port, self.token, query)
        _open_url(url)
        return 200, {"ok": True, "result": {"opened": url.split("#")[0]}}

    def open_file(self, q, b):
        """Opens a set (in Live), or shows a folder, from the project."""
        root = _project(_need(b, "project"))
        rel = str(b.get("path", ""))
        target = os.path.realpath(os.path.join(root, *rel.split("/"))) if rel else root
        if b.get("absolute"):  # an exported copy next to the project, or a set in it
            target = os.path.realpath(str(b["absolute"]))
            beside = os.path.dirname(os.path.realpath(root))
            copy = target if os.path.isdir(target) else os.path.dirname(target)
            if os.path.dirname(copy) != beside or (copy != target and not target.lower().endswith(".als")):
                return 400, _error("usage", "only a copy next to the project, or a set in it, can be opened")
        elif not (target == os.path.realpath(root) or target.startswith(os.path.realpath(root) + os.sep)):
            return 400, _error("usage", "that is outside the project")
        if not os.path.exists(target):
            return 404, _error("error", f"{rel or target} isn't there")
        # Only a Live Set (Live opens it) or a plain folder (shown, never run):
        # opening any other file would run whatever the system runs it with.
        if os.path.isdir(target) and not opening.is_package(target):
            _show_folder(target)
        elif os.path.isfile(target) and target.lower().endswith(".als"):
            _open_with_system(target)
        else:
            return 400, _error("usage", "only a Live Set or a folder can be opened")
        return 200, {"ok": True, "result": {"opened": target}}

    # --- while Live has the set open (from the plug-in) ---

    def live_action(self, q, b):
        """Has Live close the project's set, runs the action, and opens the
        set again (livehandoff). Answers at once; the page follows it with
        GET /api/live-action."""
        project = _project(_need(b, "project"))
        try:
            job = self.handoffs.start(project, _need(b, "action"), b)
        except livehandoff.HandOffError as e:
            return HTTP_STATUS.get(e.code, 400), _error(e.code, str(e))
        return 202, {"ok": True, "result": job.public()}

    def live_action_state(self, q, b):
        """The project's hand-off: running, or its outcome until the page
        says it showed it (seen=1). null when there is none to show."""
        project = _project(q.get("project", ""))
        if q.get("seen"):
            self.handoffs.seen(project)
        job = self.handoffs.get(project)
        return 200, {"ok": True, "result": None if job is None or job.seen else job.public()}

    def live_action_stop(self, q, b):
        """POST /api/live-action/stop: stops a hand-off still waiting for Live to close the set.

        Args:
            q: The query string's values.
            b: The JSON body.

        Returns:
            The HTTP status and the JSON envelope.
        """
        stopped = self.handoffs.stop(_project(_need(b, "project")))
        return 200, {"ok": True, "result": {"stopped": stopped}}

    # --- backups ---

    def backup(self, q, b):
        """Just the set: written now (dcm backup). With every sample
        collected in: started in the background (202); the page follows it
        with GET /api/backup/job."""
        project = _project(_need(b, "project"))
        ref = _need(b, "ref")
        if not b.get("collect"):
            code, env = run_cli(["-C", project, "backup", ref])
            return _status_of(env), env
        try:
            job = self.backups.start(project, ref)
        except RuntimeError as e:
            return 409, _error("busy", str(e))
        return 202, {"ok": True, "result": job.public()}

    def backup_size(self, q, b):
        """How much a backup with every sample copies."""
        project = _project(q.get("project", ""))
        try:
            return 200, {"ok": True, "result": Repo.open(project).export_size(_need(q, "ref"))}
        except R3VError as e:
            return 404, _error("error", str(e))

    def backup_job(self, q, b):
        """GET /api/backup/job: the project's backup copy, while it runs or until its result is seen.

        With ``seen`` in the query, marks a finished job's result as shown.

        Args:
            q: The query string's values.
            b: The JSON body.

        Returns:
            The HTTP status and the JSON envelope.
        """
        project = _project(q.get("project", ""))
        if q.get("seen"):
            self.backups.seen(project)
        job = self.backups.get(project)
        return 200, {"ok": True, "result": None if job is None or job.seen else job.public()}

    def backup_stop(self, q, b):
        """POST /api/backup/stop: stops the project's backup copy and removes what it had made.

        Args:
            q: The query string's values.
            b: The JSON body.

        Returns:
            The HTTP status and the JSON envelope.
        """
        return 200, {"ok": True, "result": {"stopped": self.backups.stop(_project(_need(b, "project")))}}

    # --- helpers ---

    def busy(self) -> bool:
        """Work still running (a backup copying, Live handing a set over):
        the engine must not stop for being idle while it does."""
        return (any(j.state == "copying" for j in list(self.backups.jobs.values()))
                or any(j.state in livehandoff.ACTIVE for j in list(self.handoffs.jobs.values())))

    def cmd(self, argv):
        """A route that runs a command in the project the query names."""

        def route(q, b):
            project = _project(q.get("project") or b.get("project") or "")
            code, env = run_cli(["-C", project, *argv(q, b)])
            return _status_of(env), env

        return route

    def _commit(self, q, b):
        """The ``dcm commit`` arguments for POST /api/commit.

        Args:
            q: The query string's values (unused).
            b: The JSON body: message, optional details and paths.

        Returns:
            The command's arguments.

        Raises:
            BadRequest: The message is empty.
        """
        msgs = [m for m in (b.get("message", ""), b.get("details", "")) if str(m).strip()]
        if not msgs:
            raise BadRequest("a message is required")
        args = ["commit"]
        for m in msgs:
            args += ["-m", str(m)]
        return args + [str(p) for p in b.get("paths", [])]

    def _merge(self, q, b):
        """The ``dcm merge`` arguments for POST /api/merge.

        Args:
            q: The query string's values (unused).
            b: The JSON body: branch, optional message, strategy, resolve, force.

        Returns:
            The command's arguments.
        """
        args = ["merge", _need(b, "branch")]
        if b.get("message"):
            args += ["-m", str(b["message"])]
        return args + _resolutions(b) + _force(b)


    def _undo(self, q, b):
        """The ``dcm undo`` arguments for POST /api/undo.

        Args:
            q: The query string's values (unused).
            b: The JSON body: ref, optional message, strategy, resolve, force.

        Returns:
            The command's arguments.
        """
        args = ["undo", _need(b, "ref")]
        if b.get("message"):
            args += ["-m", str(b["message"])]
        return args + _resolutions(b) + _force(b)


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


def _need(d: dict, k: str) -> str:
    """A required field of a query or body.

    Args:
        d: The query's values or the body.
        k: The field's name.

    Returns:
        The value, as a string.

    Raises:
        BadRequest: The field is missing or empty.
    """
    v = d.get(k)
    if v is None or str(v) == "":
        raise BadRequest(f"{k} is missing")
    return str(v)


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


# --- HTTP ---


class EngineServer(ThreadingHTTPServer):
    """The engine's HTTP server, which notes when it was last asked
    something (for --idle-exit)."""

    last_request: float = 0.0
    token: str = ""

    def handle_error(self, request, client_address) -> None:
        """A page that went before its answer came (the plugin's window
        closed, Live closing a set) isn't an error to log; anything else is."""
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    """Answers one HTTP request: the API's JSON routes, else the built page.

    Only requests to this computer's own address are taken, and posts only as
    JSON from the app's own page.

    Attributes:
        api: The routes.
        port: The port the server listens on (for the Host and Origin checks).
        server: The server, whose last_request it updates.
    """
    api: API
    port: int
    server: EngineServer
    server_version = "DAWCommit/" + __version__
    timeout = 30  # a client that stops sending doesn't hold a connection open

    def log_message(self, fmt, *args) -> None:  # quiet: one line per error only
        """Logs nothing (the base class logs every request)."""
        pass

    def _host_ok(self) -> bool:
        """Whether the Host header names this computer's own address and port (no DNS rebinding)."""
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{self.port}", f"localhost:{self.port}")

    def _origin_ok(self) -> bool:
        """Whether a post comes from the app's own page (or from no page at all)."""
        origin = self.headers.get("Origin")
        if origin is None:
            return True  # not from a page (curl, the device's patcher)
        return origin.lower() in (f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}")

    def do_GET(self) -> None:
        """Handles a GET request."""
        self._handle("GET")

    def do_POST(self) -> None:
        """Handles a POST request."""
        self._handle("POST")

    def _handle(self, method: str) -> None:
        """Checks a request, routes it, and sends the answer.

        Args:
            method: ``GET`` or ``POST``.
        """
        self.server.last_request = time.monotonic()  # (for --idle-exit)
        if not self._host_ok():
            return self._send(HTTPStatus.FORBIDDEN, _error("forbidden", "only this computer's own address"))
        url = urlparse(self.path)
        if not url.path.startswith("/api/"):
            if method != "GET":
                return self._send(405, _error("usage", "method not allowed"))
            return self._static(url.path)
        if url.path != "/api/hello" and not enginefile.same(self.headers.get(enginefile.HEADER) or "", self.api.token):
            return self._send(HTTPStatus.FORBIDDEN, _error("forbidden", "the request has no valid token",
                                                           hint="open the page from the plug-in, or with dcm serve --open"))
        if method == "POST":
            if not self._origin_ok() or not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return self._send(HTTPStatus.FORBIDDEN, _error("forbidden", "posts come as JSON from the app's page"))
        route = self.api.routes.get((method, url.path))
        if route is None:
            return self._send(404, _error("usage", f"no route {method} {url.path}"))
        q = {k: v[-1] for k, v in parse_qs(url.query).items()}
        try:
            body = self._body() if method == "POST" else {}
            status, out = route(q, body)
        except BadRequest as e:
            status, out = 400, _error("usage", str(e))
        except Exception as e:  # pragma: no cover - a bug: say it, keep serving
            status, out = 500, _error("error", f"{type(e).__name__}: {e}")
        self._send(status, out)

    def _body(self) -> dict:
        """The request's JSON body.

        Returns:
            The body (``{}`` when there is none).

        Raises:
            BadRequest: It's too big, isn't JSON, or isn't a JSON object.
        """
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise BadRequest("request too big")
        raw = self.rfile.read(n) if n else b"{}"
        try:
            b = json.loads(raw or b"{}")
        except ValueError:
            raise BadRequest("not JSON") from None
        if not isinstance(b, dict):
            raise BadRequest("a JSON object is expected")
        return b

    def _send(self, status: int, obj: dict) -> None:
        """Sends a JSON answer, not cached.

        Args:
            status: The HTTP status.
            obj: The JSON to send.
        """
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _static(self, path: str) -> None:
        """Sends a file of the built page; unknown paths get ``index.html``.

        Args:
            path: The URL's path.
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
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)


def make_server(port: int = 8765, idle_exit: float = 0, token: str = "") -> EngineServer:
    """The server on 127.0.0.1:port (0: any free port). idle_exit: stop after
    that many seconds without a request (the plugin starts the engine; its
    page asks every few seconds while open, so the engine goes once nothing
    shows it). token: the secret its API asks for ("": a new one, in
    ``server.token``)."""
    api = API(port, token=token)

    class BoundHandler(Handler):
        pass

    BoundHandler.api, BoundHandler.port = api, port
    handler = BoundHandler
    server = EngineServer(("127.0.0.1", port), handler)
    handler.port = api.port = server.server_address[1]  # (port 0: the one picked)
    server.last_request = time.monotonic()
    server.token = api.token
    if idle_exit > 0:
        threading.Thread(target=_stop_when_idle, args=(server, idle_exit, api.busy), daemon=True).start()
    return server


def _stop_when_idle(server: EngineServer, idle: float, busy: Callable[[], bool] = lambda: False) -> None:
    """Shuts the server down once no request has come for a while (for ``--idle-exit``).

    Runs until then, so call it in a thread.

    Args:
        server: The server to watch and stop.
        idle: Seconds without a request before it stops.
        busy: True while work is running (a backup, a hand-off), which counts
            as being used.
    """
    step = min(1.0, idle / 4)
    while True:
        time.sleep(step)
        if busy():  # (a copy or hand-off running counts as being used)
            server.last_request = time.monotonic()
        elif time.monotonic() - server.last_request >= idle:
            server.shutdown()
            return


def serve(port: int = 8765, open_browser: bool = False, idle_exit: float = 0) -> None:  # pragma: no cover
    """Runs the app's server (``dcm serve``) until Ctrl+C, or until idle.

    One engine runs per user (enginefile.hold): when one already does, this
    says where (and opens it, with open_browser) instead of starting another.

    Args:
        port: The port to listen on, on 127.0.0.1 (0: any free one).
        open_browser: Open the page in the browser once it's up.
        idle_exit: Stop after this many seconds without a request (0: never).
    """
    release = enginefile.hold()
    if release is None:
        card = enginefile.read()
        if card is None:
            print("DAW Commit's engine is already running (starting up)", flush=True)
            return
        url = enginefile.page_url(card["port"], card["token"])
        print(f"DAW Commit is already running at {url}", flush=True)
        if open_browser:
            webbrowser.open(url)
        return
    try:
        server = make_server(port, idle_exit)
        bound = server.server_address[1]
        enginefile.write(bound, server.token)
        url = enginefile.page_url(bound, server.token)
        print(f"DAW Commit at {url}  (Ctrl+C to stop)", flush=True)
        if open_browser:
            threading.Timer(0.3, webbrowser.open, (url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            enginefile.remove(server.token)
            server.server_close()
    finally:
        release()
