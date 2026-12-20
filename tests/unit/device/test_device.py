# The Max for Live device: an unfrozen .amxd (header and patcher JSON), its
# install into the User Library, and its launcher (Node's test runner).
import io
import json
import os
import shutil
import struct
import subprocess

import pytest

from abletoncommit import device
from abletoncommit.cli import main as climain

from ...conftest import ROOT


def test_amxd_layout():
    data = device.amxd()
    assert data[:4] == b"ampf" and struct.unpack("<I", data[4:8])[0] == 4 and data[8:12] == b"aaaa"
    assert data[12:16] == b"meta" and data[24:28] == b"ptch"
    n = struct.unpack("<I", data[28:32])[0]
    assert len(data) == 32 + n and data.endswith(b"\n\x00")
    kind, patch = device.read_amxd(data)
    assert kind == b"aaaa" and patch == device.patcher()
    with pytest.raises(ValueError):
        device.read_amxd(b"nope")


def test_patcher_passes_audio_and_shows_the_page():
    p = device.patcher()["patcher"]
    boxes = {b["box"]["id"]: b["box"] for b in p["boxes"]}
    by_text = {b.get("text", b["maxclass"]): id for id, b in boxes.items()}
    lines = {(l["patchline"]["source"][0], l["patchline"]["source"][1], l["patchline"]["destination"][0],
              l["patchline"]["destination"][1]) for l in p["lines"]}
    plugin, plugout = by_text["plugin~"], by_text["plugout~"]
    assert (plugin, 0, plugout, 0) in lines and (plugin, 1, plugout, 1) in lines  # left and right through
    web = boxes[by_text["jweb"]]
    assert web["url"] == "http://127.0.0.1:8765/?view=device" and web["presentation"] == 1
    assert web["presentation_rect"] == [0.0, 0.0, 560.0, 169.0]
    node = next(id for id, b in boxes.items() if b.get("text", "").startswith("node.script acm-launcher.js"))
    assert (node, 0, by_text["jweb"], 0) in lines  # the launcher sets the page
    assert "@autostart 1" in boxes[node]["text"]
    assert p["openinpresentation"] == 1 and p["devicewidth"] == 560.0
    assert p["project"]["amxdtype"] == 1633771873  # "aaaa", as Live's own template says
    ids = set(boxes)
    for l in p["lines"]:
        assert l["patchline"]["source"][0] in ids and l["patchline"]["destination"][0] in ids


LIVE_TEMPLATE = "/Applications/Ableton Live 12 Suite.app/Contents/App-Resources/Misc/Max Devices/Max Audio Effect.amxd"


@pytest.mark.skipif(not os.path.exists(LIVE_TEMPLATE), reason="needs Ableton Live 12 Suite installed")
def test_same_layout_as_lives_own_template():
    """Live's empty "Max Audio Effect" device: the same header and chunks,
    and its patcher has the fields this one sets."""
    theirs = open(LIVE_TEMPLATE, "rb").read()
    ours = device.amxd()
    assert theirs[:28] == ours[:28]  # ampf, 4, aaaa, meta, 4, 0, ptch
    kind, patch = device.read_amxd(theirs)
    assert kind == b"aaaa" and patch["patcher"]["project"]["amxdtype"] == 1633771873
    names = {b["box"].get("text") for b in patch["patcher"]["boxes"]}
    assert {"plugin~", "plugout~"} <= names


def test_install(tmp_path):
    res = device.install(str(tmp_path / "dev"), acm="/opt/acm")
    folder = tmp_path / "dev"
    assert sorted(os.listdir(folder)) == sorted(res["files"])
    assert json.loads((folder / "acm-path.json").read_text()) == {"acm": "/opt/acm"}
    assert device.read_amxd((folder / device.DEVICE_NAME).read_bytes())[0] == b"aaaa"
    assert "launch(" in (folder / device.LAUNCHER).read_text()
    assert "acm device install" in (folder / device.HELP).read_text()


def test_default_folder_is_the_user_library(monkeypatch):
    monkeypatch.setattr(device.sys, "platform", "darwin")
    assert device.default_folder().endswith(os.path.join("Music", "Ableton", "User Library", "Presets",
                                                         "Audio Effects", "Max Audio Effect", "Ableton Commit"))
    monkeypatch.setattr(device.sys, "platform", "win32")
    assert os.path.join("Documents", "Ableton", "User Library") in device.default_folder()


def test_acm_path(tmp_path, monkeypatch):
    acm = tmp_path / "acm"
    acm.write_text("#!/bin/sh\n")
    monkeypatch.setattr(device.sys, "argv", [str(acm)])
    assert device.acm_path() == str(acm)
    monkeypatch.setattr(device.sys, "argv", ["/usr/bin/python3"])
    monkeypatch.setattr(device.shutil, "which", lambda name: "/found/acm")
    assert device.acm_path() == "/found/acm"


def test_cli(tmp_path):
    out = io.StringIO()
    code = climain.main(["device", "install", "--to", str(tmp_path / "d"), "--json"], out, io.StringIO())
    r = json.loads(out.getvalue())
    assert code == 0 and r["result"]["folder"] == str(tmp_path / "d")
    out = io.StringIO()
    code = climain.main(["device", "build", "--to", str(tmp_path / "x.amxd"), "--json"], out, io.StringIO())
    assert code == 0 and (tmp_path / "x.amxd").read_bytes() == device.amxd()
    code = climain.main(["device", "build", "--json"], io.StringIO(), io.StringIO())
    assert code == 2


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_launcher_with_node():
    p = subprocess.run(["node", "--test", "tests/device/launcher.test.js"], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stdout + p.stderr
