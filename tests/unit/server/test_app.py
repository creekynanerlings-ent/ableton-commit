# The app's server: each route answers what the matching `dcm --json`
# command does, errors map to HTTP statuses, and only this computer's own
# page can change anything.
import http.client
import io
import json
import os
import shutil
import threading
import time
from urllib.parse import quote

import pytest

from dawcommit.cli import main as climain
from dawcommit.platform import livecheck
from dawcommit.server import app as appmod
from dawcommit.server import registry

from ...conftest import LIVE, write

TOKEN = "test-token-0123456789"


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(livecheck, "open_set", lambda root: "")
    monkeypatch.setattr(livecheck, "running", lambda: False)
    srv = appmod.make_server(0, token=TOKEN)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()


class Client:
    def __init__(self, port: int, token: str = TOKEN) -> None:
        self.port = port
        self.token = token

    def req(self, method: str, path: str, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = {"Host": f"127.0.0.1:{self.port}", "X-DCM-Token": self.token}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw

    def get(self, path, **q):
        qs = "&".join(f"{k}={quote(str(v))}" for k, v in q.items())
        return self.req("GET", path + ("?" + qs if qs else ""))

    def post(self, path, body, **kw):
        return self.req("POST", path, body, **kw)


@pytest.fixture
def client(server):
    return Client(server)


@pytest.fixture
def proj(new_project, monkeypatch, client):
    monkeypatch.setenv("R3V_AUTHOR", "yi")
    root = new_project()
    status, r = client.post("/api/projects", {"path": root, "init": True})
    assert status == 200, r
    return root


def cli(*args):
    out = io.StringIO()
    code = climain.main([*args, "--json"], out, io.StringIO())
    return code, json.loads(out.getvalue())


def test_projects_add_init_and_remove(client, new_project, monkeypatch):
    monkeypatch.setenv("R3V_AUTHOR", "yi")
    root = new_project()
    status, r = client.post("/api/projects", {"path": root})
    assert status == 404 and r["error"]["code"] == "not_a_project"  # not tracked yet
    status, r = client.post("/api/projects", {"path": root, "init": True})
    assert status == 200 and r["result"]["projects"] == [{"path": root, "name": "Song", "missing": False}]
    client.post("/api/projects", {"path": root})  # once on the list
    assert len(client.get("/api/projects")[1]["result"]["projects"]) == 1
    status, r = client.post("/api/projects", {"path": "/no/such/folder"})
    assert status == 400
    shutil.move(root, root + " moved")
    assert client.get("/api/projects")[1]["result"]["projects"][0]["missing"] is True
    status, r = client.post("/api/projects/remove", {"path": root})
    assert r["result"]["projects"] == []


def test_init_lists_the_project(new_project, monkeypatch):
    monkeypatch.setenv("R3V_AUTHOR", "yi")
    root = new_project()
    cli("-C", root, "init")
    assert registry.listed_paths() == [root]


def test_routes_answer_as_the_command_line(client, proj):
    write(proj, "notes.txt", "x")
    status, r = client.get("/api/status", project=proj)
    code, want = cli("-C", proj, "status")
    assert status == 200 and r == want
    status, r = client.post("/api/commit", {"project": proj, "message": "First", "details": "Details."})
    assert status == 200 and r["result"]["saved"]["message"] == "First\n\nDetails."
    status, r = client.get("/api/log", project=proj, n=5)
    assert r == cli("-C", proj, "log", "-n", "5")[1]
    status, r = client.post("/api/branch", {"project": proj, "op": "new", "name": "idea"})
    assert status == 200 and r["result"]["key"] == "idea"
    assert client.get("/api/branches", project=proj)[1] == cli("-C", proj, "branch")[1]
    write(proj, "idea.txt", "x")
    client.post("/api/commit", {"project": proj, "message": "idea"})
    status, r = client.post("/api/switch", {"project": proj, "branch": "main"})
    assert status == 200 and r["result"]["branch"] == "main"
    status, r = client.get("/api/merge/preview", project=proj, branch="idea")
    assert r["result"]["action"] == "merge"
    status, r = client.post("/api/merge", {"project": proj, "branch": "idea"})
    assert status == 200 and r["result"]["action"] == "merged"
    status, r = client.get("/api/diff", project=proj, **{"from": "HEAD~1", "to": "HEAD"})
    assert [f["path"] for f in r["result"]["files"]] == ["idea.txt"]
    status, r = client.post("/api/goto", {"project": proj, "ref": "HEAD~1"})
    assert status == 200 and r["result"]["older"] is True
    status, r = client.post("/api/goto", {"project": proj, "ref": "latest"})
    assert r["result"]["older"] is False
    status, r = client.get("/api/undo/preview", project=proj, ref="HEAD")
    assert status == 200 and r["result"]["action"] == "undo" and r["result"]["message"].startswith("Undo")
    status, r = client.post("/api/undo", {"project": proj, "ref": "HEAD", "message": "Take the merge back"})
    assert status == 200 and r["result"]["action"] == "undone"
    assert r["result"]["saved"]["message"] == "Take the merge back"
    assert not os.path.exists(os.path.join(proj, "idea.txt"))


def test_errors_map_to_http_statuses(client, proj, monkeypatch):
    client.post("/api/commit", {"project": proj, "message": "v2"})
    client.post("/api/branch", {"project": proj, "op": "new", "name": "b"})
    shutil.copy(LIVE / "Split-B.als", os.path.join(proj, "Song.als"))
    client.post("/api/commit", {"project": proj, "message": "B"})
    client.post("/api/switch", {"project": proj, "branch": "main"})
    shutil.copy(LIVE / "Split-A.als", os.path.join(proj, "Song.als"))
    client.post("/api/commit", {"project": proj, "message": "A"})
    status, r = client.post("/api/merge", {"project": proj, "branch": "b"})
    assert status == 409 and r["error"]["conflicts"][0]["key"].startswith("Song.als#track:14/")
    status, r = client.post("/api/merge", {"project": proj, "branch": "b", "resolve": {"Song.als#track:14": "both"}})
    assert status == 200
    monkeypatch.setattr(livecheck, "open_set", lambda root: "Song.als")
    status, r = client.post("/api/switch", {"project": proj, "branch": "b"})
    assert status == 423 and r["error"]["code"] == "set_open_in_live"
    status, r = client.post("/api/commit", {"project": proj, "message": ""})
    assert status == 400 and r["error"]["code"] == "usage"
    status, r = client.get("/api/status", project="/not/listed")
    assert status == 400 and "not on the list" in r["error"]["message"]
    status, r = client.get("/api/nope")
    assert status == 404
    c = http.client.HTTPConnection("127.0.0.1", client.port, timeout=30)
    c.request("POST", "/api/commit", body=b"{x", headers={"Host": f"127.0.0.1:{client.port}", "X-DCM-Token": TOKEN,
                                                          "Content-Type": "application/json"})
    assert c.getresponse().status == 400  # not JSON
    c.close()


def test_only_this_computers_page(client, proj):
    status, _ = client.req("GET", "/api/projects", headers={"Host": "evil.example"})
    assert status == 403  # (DNS rebinding)
    status, _ = client.req("POST", "/api/commit", None, {"Content-Type": "application/x-www-form-urlencoded",
                                                         "Content-Length": "0"})
    assert status == 403  # a form post from another site
    status, _ = client.post("/api/commit", {"project": proj, "message": "x"}, headers={"Origin": "http://evil.example"})
    assert status == 403
    status, r = client.post("/api/commit", {"project": proj, "message": "ok"},
                            headers={"Origin": f"http://127.0.0.1:{client.port}"})
    assert status == 200


def test_live_and_open(client, proj, monkeypatch):
    opened, shown = [], []
    monkeypatch.setattr(appmod, "_open_with_system", opened.append)
    monkeypatch.setattr(appmod, "_show_folder", shown.append)
    monkeypatch.setattr(livecheck, "running", lambda: True)
    monkeypatch.setattr(livecheck, "open_set", lambda root: "?")
    assert client.get("/api/live", project=proj)[1]["result"] == {"running": True, "open_set": "?"}
    status, _ = client.post("/api/open", {"project": proj, "path": "Song.als"})
    assert status == 200 and opened == [os.path.realpath(os.path.join(proj, "Song.als"))]
    status, _ = client.post("/api/open", {"project": proj, "path": "../../etc/passwd"})
    assert status == 400
    status, _ = client.post("/api/open", {"project": proj, "absolute": "/etc"})
    assert status == 400
    status, _ = client.post("/api/open", {"project": proj, "path": "nope.als"})
    assert status == 404
    client.post("/api/commit", {"project": proj, "message": "v"})
    assert client.post("/api/export", {"project": proj, "ref": "HEAD"})[0] == 404  # (now: /api/backup)
    _, env = appmod.run_cli(["-C", proj, "backup", "HEAD", "--collect"])
    status, _ = client.post("/api/open", {"project": proj, "absolute": env["result"]["folder"]})
    assert status == 200 and shown == [os.path.realpath(env["result"]["folder"])]  # (a copy next to the project)


def test_open_runs_nothing_but_live_sets_and_folders(client, proj, monkeypatch):
    opened, shown = [], []
    monkeypatch.setattr(appmod, "_open_with_system", opened.append)
    monkeypatch.setattr(appmod, "_show_folder", shown.append)
    for name in ("run me.command", "notes.txt", "Song.als.sh"):
        with open(os.path.join(proj, name), "w") as f:
            f.write("#!/bin/sh\necho hi\n")
    os.makedirs(os.path.join(proj, "Evil.app", "Contents"))
    os.makedirs(os.path.join(proj, "Thing.VST3"))
    for path in ("run me.command", "notes.txt", "Song.als.sh", "Evil.app", "Thing.VST3"):
        status, r = client.post("/api/open", {"project": proj, "path": path})
        assert status == 400 and "only a Live Set or a folder" in r["error"]["message"], path
    assert opened == [] and shown == []
    assert client.post("/api/open", {"project": proj, "path": "Samples"})[0] == 200
    assert client.post("/api/open", {"project": proj})[0] == 200  # (the project folder itself)
    assert shown == [os.path.realpath(os.path.join(proj, "Samples")), os.path.realpath(proj)]


def test_only_live_projects_can_be_added(client, tmp_path, monkeypatch):
    monkeypatch.setenv("R3V_AUTHOR", "yi")
    plain = tmp_path / "Downloads"
    plain.mkdir()
    (plain / "run me.command").write_text("echo hi")
    for init in (False, True):
        status, r = client.post("/api/projects", {"path": str(plain), "init": init})
        assert status == 400 and "isn't an Ableton Live project" in r["error"]["message"]
    assert not (plain / ".r3v").exists()
    assert client.get("/api/projects")[1]["result"]["projects"] == []
    # A Live Set at the top, or Ableton Project Info, is enough.
    for name, make in (("Set only", lambda d: (d / "Idea.ALS").write_bytes(b"")),
                       ("Info only", lambda d: (d / "Ableton Project Info").mkdir())):
        d = tmp_path / name
        d.mkdir()
        make(d)
        assert appmod._live_project(str(d))
    assert not appmod._live_project(str(plain))


def test_page_and_its_assets(client, tmp_path, monkeypatch):
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><title>DAW Commit</title>")
    (web / "assets" / "app.js").write_text("console.log(1)")
    monkeypatch.setattr(appmod, "web_root", lambda: str(web))
    status, body = client.req("GET", "/")
    assert status == 200 and b"DAW Commit" in body
    status, body = client.req("GET", "/assets/app.js")
    assert body == b"console.log(1)"
    status, body = client.req("GET", "/history")  # the page's own views
    assert b"DAW Commit" in body
    status, body = client.req("GET", "/../../../etc/passwd")
    assert b"root:" not in body
    status, _ = client.req("POST", "/", {})
    assert status == 405


def test_page_not_built(client, tmp_path, monkeypatch):
    monkeypatch.setattr(appmod, "web_root", lambda: str(tmp_path / "none"))
    status, body = client.req("GET", "/")
    assert status == 200 and b"npm run build" in body


def test_version(client):
    status, r = client.get("/api/version")
    assert status == 200 and r["result"]["version"]


def test_current_project_follows_live(client, proj, monkeypatch):
    monkeypatch.setattr(livecheck, "running", lambda: True)
    monkeypatch.setattr(livecheck, "open_set", lambda root: "Song.als" if root == proj else "")
    assert client.get("/api/current")[1]["result"] == {"project": proj}
    monkeypatch.setattr(livecheck, "open_set", lambda root: "?")  # can't tell: none
    assert client.get("/api/current")[1]["result"] == {"project": ""}
    monkeypatch.setattr(livecheck, "running", lambda: False)
    assert client.get("/api/current")[1]["result"] == {"project": ""}


def test_open_app(client, monkeypatch):
    opened = []
    monkeypatch.setattr(appmod, "_open_url", opened.append)
    status, r = client.post("/api/open-app", {"tab": "history"})
    base = f"http://127.0.0.1:{client.port}/?view=app"
    assert status == 200 and opened == [base + f"&tab=history#t={TOKEN}"]
    assert r["result"]["opened"] == base + "&tab=history"  # (the token isn't sent back)
    client.post("/api/open-app", {"tab": "<script>"})
    assert opened[-1] == base + f"#t={TOKEN}"


def test_idle_exit_stops_once_nothing_asks():
    import time

    srv = appmod.make_server(0, idle_exit=0.6)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    c = Client(srv.server_address[1], srv.token)
    for _ in range(4):  # asked every 0.3 s: stays up
        assert c.get("/api/version")[0] == 200
        time.sleep(0.3)
    t.join(timeout=5)  # then nobody asks: it stops
    assert not t.is_alive()
    srv.server_close()


def test_idle_exit_waits_while_work_runs():
    import time
    from types import SimpleNamespace

    srv = appmod.make_server(0, idle_exit=0.4)
    api = srv.api
    copy = api.backups.jobs["p"] = SimpleNamespace(state="copying")  # a long backup, nobody asking
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    time.sleep(1.2)
    assert t.is_alive()
    copy.state = "done"
    api.handoffs.jobs["p"] = SimpleNamespace(state="closing")  # Live asking to save: still up
    time.sleep(1.2)
    assert t.is_alive()
    api.handoffs.jobs["p"].state = "done"
    t.join(timeout=5)  # nothing running, nobody asking: it stops
    assert not t.is_alive()
    srv.server_close()


def test_no_idle_exit_by_default():
    import time

    srv = appmod.make_server(0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    time.sleep(0.3)
    assert t.is_alive()
    srv.shutdown()
    srv.server_close()


def test_live_action_closes_switches_and_reopens(client, proj, monkeypatch):
    """From the plug-in: the set is open in Live; the engine moves Live to the
    placeholder, switches, and opens the set again."""
    from dawcommit.server import livehandoff

    assert client.post("/api/commit", {"project": proj, "message": "v1"})[0] == 200
    assert client.post("/api/branch", {"project": proj, "op": "new", "name": "idea"})[0] == 200
    showing = {"set": "Song.als"}
    opened = []

    def opener(path):
        opened.append(path)
        showing["set"] = "" if path.endswith(livehandoff.PLACEHOLDER) else os.path.basename(path)

    monkeypatch.setattr(livehandoff, "open_in_live", opener)
    monkeypatch.setattr(livehandoff, "make_placeholder", lambda: "/cfg/" + livehandoff.PLACEHOLDER)
    monkeypatch.setattr(livecheck, "running", lambda: True)
    monkeypatch.setattr(livecheck, "open_set", lambda root: showing["set"])
    monkeypatch.setattr(livecheck, "shows", lambda name: showing["set"] == "" and "switching" in name)
    monkeypatch.setattr(livehandoff, "SETTLE", 0.05)
    # the plain route refuses while the set is open
    assert client.post("/api/switch", {"project": proj, "branch": "main"})[0] == 423
    status, r = client.post("/api/live-action", {"project": proj, "action": "switch", "branch": "main"})
    assert status == 202, r
    for _ in range(300):
        state = client.get("/api/live-action", project=proj)[1]["result"]
        if state["state"] not in ("closing", "working", "reopening"):
            break
        time.sleep(0.01)
    assert state["state"] == "done" and state["ok"], state
    assert opened == ["/cfg/" + livehandoff.PLACEHOLDER, os.path.join(proj, "Song.als")]
    assert client.get("/api/status", project=proj)[1]["result"]["branch"] == "main"
    # shown once
    assert client.get("/api/live-action", project=proj, seen=1)[1]["result"] is None
    assert client.post("/api/live-action", {"project": proj, "action": "nope"})[0] == 400


def test_backup_both_kinds_and_open(client, proj, monkeypatch):
    """The plug-in's Back up: just the set in vc-backups, or a copy next to
    the project with its samples; either can be opened afterwards."""
    opened = []
    monkeypatch.setattr(appmod, "_open_with_system", opened.append)
    client.post("/api/commit", {"project": proj, "message": "v"})
    status, r = client.post("/api/backup", {"project": proj, "ref": "main"})
    assert status == 200 and r["result"]["kind"] == "save", r
    (f,) = r["result"]["files"]
    assert os.path.dirname(f) == os.path.join(proj, "vc-backups") and os.path.exists(f)
    rel = os.path.relpath(f, proj).replace(os.sep, "/")
    assert client.post("/api/open", {"project": proj, "path": rel})[0] == 200
    assert client.get("/api/status", project=proj)[1]["result"]["changes"] == []
    # How much collecting copies, then the copy in the background.
    size = client.get("/api/backup/size", project=proj, ref="main")[1]["result"]
    assert size["bytes"] > 0 and size["files"] >= 1
    status, r = client.post("/api/backup", {"project": proj, "ref": "HEAD", "collect": True})
    assert status == 202 and r["result"]["state"] == "copying", r
    job = _follow_backup(client, proj)
    assert job["state"] == "done" and job["done"] == job["total"] == size["bytes"], job
    res = job["result"]
    assert res["kind"] == "collect" and os.path.isdir(res["folder"])
    # shown once
    assert client.get("/api/backup/job", project=proj, seen=1)[1]["result"] is None
    (s,) = res["files"]
    assert client.post("/api/open", {"project": proj, "absolute": s})[0] == 200
    assert opened[-1] == os.path.realpath(s)
    # Only a set in such a copy, not any file in it.
    other = os.path.join(res["folder"], "Ableton Project Info")
    assert client.post("/api/open", {"project": proj, "absolute": os.path.join(other, "x.cfg")})[0] == 400


def test_backup_collect_without_room_fails_with_why(client, proj, monkeypatch):
    from dawcommit.project import checkout

    client.post("/api/commit", {"project": proj, "message": "v"})
    monkeypatch.setattr(checkout, "free_space", lambda folder: 0)
    size = client.get("/api/backup/size", project=proj, ref="main")[1]["result"]
    assert size["free"] == 0
    status, r = client.post("/api/backup", {"project": proj, "ref": "main", "collect": True})
    assert status == 202, r
    job = _follow_backup(client, proj)
    assert job["state"] == "failed" and "not enough disk space" in job["message"], job
    assert not os.path.exists(job["folder"])


def _follow_backup(client, proj):
    for _ in range(500):
        job = client.get("/api/backup/job", project=proj)[1]["result"]
        if job and job["state"] != "copying":
            return job
        time.sleep(0.01)
    raise AssertionError(job)


def test_backup_collect_can_be_stopped(client, proj, monkeypatch):
    """Stopping a long copy: the half-made copy is removed."""
    from dawcommit.project.checkout import CheckoutMixin

    client.post("/api/commit", {"project": proj, "message": "v"})
    real = CheckoutMixin.export
    started, stopping = threading.Event(), threading.Event()

    def slow(self, ref, dir, progress=None):
        def p(done):
            started.set()
            stopping.wait(5)  # (the page has asked to stop by now)
            progress(done)
        return real(self, ref, dir, p)

    monkeypatch.setattr(CheckoutMixin, "export", slow)
    assert client.post("/api/backup", {"project": proj, "ref": "HEAD", "collect": True})[0] == 202
    assert client.post("/api/backup", {"project": proj, "ref": "HEAD", "collect": True})[0] == 409
    assert started.wait(5)
    assert client.post("/api/backup/stop", {"project": proj})[1]["result"]["stopped"]
    stopping.set()
    job = _follow_backup(client, proj)
    assert job["state"] == "stopped" and not os.path.exists(job["folder"]), job


def test_show_file_history_check_and_keep(client, proj):
    write(proj, "a.txt", "old")
    client.post("/api/commit", {"project": proj, "message": "old"})
    write(proj, "a.txt", "new")
    client.post("/api/commit", {"project": proj, "message": "new"})
    status, r = client.get("/api/show", project=proj, ref="HEAD")
    assert status == 200 and r == cli("-C", proj, "show", "HEAD")[1]
    assert [c["path"] for c in r["result"]["changes"]] == ["a.txt"]
    status, r = client.get("/api/file-history", project=proj, file="a.txt")
    assert status == 200 and [e["version"]["message"] for e in r["result"]["history"]] == ["new", "old"]
    status, r = client.get("/api/check", project=proj)
    assert status == 200 and r == cli("-C", proj, "check")[1]
    assert client.get("/api/show", project=proj)[0] == 400  # (ref needed)
    client.post("/api/goto", {"project": proj, "ref": "HEAD~1"})
    status, r = client.post("/api/keep", {"project": proj, "message": "back to old"})
    assert status == 200 and r["result"]["saved"]["message"] == "back to old"
    assert client.post("/api/keep", {"project": proj})[0] == 400


def test_a_page_gone_before_its_answer_doesnt_stop_the_engine(client, proj):
    """The plug-in's window closed mid-request (Live closing a set): the
    engine keeps answering."""
    import socket

    for _ in range(3):
        s = socket.create_connection(("127.0.0.1", client.port))
        s.sendall(f"GET /api/status?project={quote(proj)} HTTP/1.1\r\nHost: 127.0.0.1:{client.port}\r\n"
                  f"X-DCM-Token: {TOKEN}\r\n\r\n".encode())
        s.close()  # before the answer
    assert client.get("/api/projects")[0] == 200

def test_api_needs_the_token(client, proj):
    for headers in ({"X-DCM-Token": ""}, {"X-DCM-Token": "wrong"}):
        status, r = client.req("GET", "/api/projects", headers=headers)
        assert status == 403 and r["error"]["code"] == "forbidden"
        status, r = client.req("POST", "/api/commit", {"project": proj, "message": "x"}, headers=headers)
        assert status == 403
    bare = http.client.HTTPConnection("127.0.0.1", client.port, timeout=30)
    bare.request("GET", "/api/version", headers={"Host": f"127.0.0.1:{client.port}"})  # no header at all
    assert bare.getresponse().status == 403
    bare.close()
    assert client.get("/api/projects")[0] == 200  # with it


def test_page_needs_no_token(client):
    status, _ = client.req("GET", "/", headers={"X-DCM-Token": ""})
    assert status == 200


def test_hello_proves_the_engine_without_the_token(client):
    from dawcommit.server import enginefile

    nonce = "0123456789abcdef0123456789abcdef"
    status, r = client.req("GET", f"/api/hello?nonce={nonce}", headers={"X-DCM-Token": ""})
    assert status == 200 and r["result"]["proof"] == enginefile.proof(TOKEN, nonce)
    assert TOKEN not in json.dumps(r)
    for bad in ("", "abc", "Z" * 32, "0" * 200):
        assert client.req("GET", f"/api/hello?nonce={bad}", headers={"X-DCM-Token": ""})[0] == 400


# --- FastAPI: the request checks answer as the server always did ---

def test_bad_requests_are_usage_errors(client, proj):
    def usage(status_r):
        status, r = status_r
        assert status == 400 and r["ok"] is False and r["error"]["code"] == "usage" and r["error"]["exit"] == 2
        return r["error"]["message"]

    assert usage(client.post("/api/switch", {"project": proj})) == "branch is missing"
    assert usage(client.post("/api/switch", {"project": proj, "branch": ""})) == "branch is missing"
    assert usage(client.post("/api/switch", {})) == "project is missing"
    assert usage(client.get("/api/show", project=proj)) == "ref is missing"
    assert usage(client.get("/api/log", project=proj, n="lots")).startswith("n: ")
    assert usage(client.post("/api/commit", {"project": proj, "message": "x", "paths": "Song.als"})).startswith("paths: ")
    assert usage(client.post("/api/merge", {"project": proj, "branch": "b", "resolve": ["x"]})).startswith("resolve: ")
    assert usage(_raw(client, b"{x")) == "not JSON"
    assert usage(_raw(client, b"[1, 2]")) == "a JSON object is expected"
    assert usage(_raw(client, b"{}", length=str((1 << 20) + 1))) == "request too big"
    # Numbers where text is expected are taken as text, as before.
    status, r = client.post("/api/commit", {"project": proj, "message": 5})
    assert status == 200 and r["result"]["saved"]["message"] == "5"


def _raw(client, body: bytes, length: str = ""):
    c = http.client.HTTPConnection("127.0.0.1", client.port, timeout=30)
    c.putrequest("POST", "/api/commit", skip_host=True, skip_accept_encoding=True)
    for k, v in (("Host", f"127.0.0.1:{client.port}"), ("X-DCM-Token", TOKEN), ("Content-Type", "application/json"),
                 ("Content-Length", length or str(len(body)))):
        c.putheader(k, v)
    c.endheaders()
    try:
        c.send(body)
        r = c.getresponse()
        return r.status, json.loads(r.read())
    finally:
        c.close()


def test_routes_methods_and_the_page(client):
    status, r = client.get("/api/nope")
    assert status == 404 and r["error"]["message"] == "no route GET /api/nope"
    status, r = client.post("/api/version", {})
    assert status == 404 and r["error"]["message"] == "no route POST /api/version"
    status, r = client.post("/history", {})
    assert status == 405 and r["error"]["message"] == "method not allowed"
    assert client.get("/api")[0] == 404  # (not the page)


def test_api_docs_only_when_developing(monkeypatch):
    for dev, want in (("", 404), ("1", 200)):
        if dev:
            monkeypatch.setenv("DCM_DEV", dev)
        srv = appmod.make_server(0, token=TOKEN)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            c = Client(srv.server_address[1])
            for path in ("/api/docs", "/api/openapi.json"):
                assert c.get(path)[0] == want, (dev, path)
                assert c.req("GET", path, headers={"X-DCM-Token": ""})[0] == 403  # (behind the token, too)
            if dev:
                schema = c.get("/api/openapi.json")[1]
                assert "/api/commit" in schema["paths"] and "/{path}" not in schema["paths"]
        finally:
            srv.shutdown()
            srv.server_close()


def test_slow_commands_dont_hold_up_others(client, proj, monkeypatch):
    """Each route runs in a thread of its own: a slow command (a big commit)
    doesn't keep the page's other requests waiting."""
    real = appmod.run_cli
    gate = threading.Event()

    def slow(args):
        if "status" in args:
            gate.wait(10)
        return real(args)

    monkeypatch.setattr(appmod, "run_cli", slow)
    out = []
    waiting = threading.Thread(target=lambda: out.append(client.get("/api/status", project=proj)[0]))
    waiting.start()
    time.sleep(0.3)
    assert client.get("/api/branches", project=proj)[0] == 200  # answered while status waits
    gate.set()
    waiting.join(10)
    assert out == [200]
