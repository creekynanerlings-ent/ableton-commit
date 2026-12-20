"""The Max for Live device: an audio effect that passes audio through and
shows the app's device strip (acm serve's ?view=device) in Live's device
view, starting acm serve when it isn't running (acm-launcher.js, run by
Node for Max).

The device is written here, not in Max: an unfrozen .amxd is a short header
and the patcher as JSON. `acm device install` puts it, with the script and
a help page beside it, in Live's User Library, and records where acm is
(Live doesn't run with your shell's PATH).
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import sys
from importlib import resources

DEVICE_NAME = "Ableton Commit.amxd"
LAUNCHER = "acm-launcher.js"
HELP = "device-help.html"
PATH_FILE = "acm-path.json"

PORT = 8765
WIDTH, HEIGHT = 560, 169  # Live's device view is 169 px high
PAGE = f"http://127.0.0.1:{PORT}/?view=device"

# The device type in the header: an audio effect (instruments are "iiii",
# MIDI effects "mmmm").
AUDIO_EFFECT = b"aaaa"


def _box(id: str, rect: list[float], **fields) -> dict:
    return {"box": {"id": id, "patching_rect": rect, **fields}}


def _line(src: str, outlet: int, dst: str, inlet: int) -> dict:
    return {"patchline": {"source": [src, outlet], "destination": [dst, inlet]}}


def patcher() -> dict:
    """The device's patcher: audio in to audio out, the page in a jweb, and
    the launcher telling the jweb where the page is."""
    boxes = [
        _box("obj-1", [30.0, 30.0, 52.0, 22.0], maxclass="newobj", text="plugin~", numinlets=2, numoutlets=2,
             outlettype=["signal", "signal"]),
        _box("obj-2", [30.0, 260.0, 60.0, 22.0], maxclass="newobj", text="plugout~", numinlets=2, numoutlets=2,
             outlettype=["signal", "signal"]),
        _box("obj-3", [30.0, 300.0, float(WIDTH), float(HEIGHT)], maxclass="jweb", numinlets=1, numoutlets=1,
             outlettype=[""], presentation=1, presentation_rect=[0.0, 0.0, float(WIDTH), float(HEIGHT)],
             url=PAGE, rendermode=1),
        _box("obj-4", [140.0, 90.0, 330.0, 22.0], maxclass="newobj",
             text=f"node.script {LAUNCHER} @autostart 1 @watch 0", numinlets=1, numoutlets=2, outlettype=["", ""],
             saved_object_attributes={"autostart": 1, "defer": 0, "watch": 0}),
        _box("obj-5", [140.0, 40.0, 38.0, 22.0], maxclass="message", text="start", numinlets=2, numoutlets=1,
             outlettype=[""]),
        _box("obj-6", [200.0, 30.0, 330.0, 40.0], maxclass="comment", numinlets=1, numoutlets=0,
             text="Ableton Commit: the app's page (acm serve) in the device. Audio passes through."),
    ]
    lines = [
        _line("obj-1", 0, "obj-2", 0),
        _line("obj-1", 1, "obj-2", 1),
        _line("obj-5", 0, "obj-4", 0),
        _line("obj-4", 0, "obj-3", 0),
    ]
    return {
        "patcher": {
            "fileversion": 1,
            "appversion": {"major": 8, "minor": 6, "revision": 0, "architecture": "x64", "modernui": 1},
            "classnamespace": "box",
            "rect": [100.0, 100.0, 640.0, 520.0],
            "openrect": [0.0, 0.0, 0.0, float(HEIGHT)],
            "openinpresentation": 1,
            "devicewidth": float(WIDTH),
            "default_fontsize": 12.0,
            "gridsize": [15.0, 15.0],
            "boxes": boxes,
            "lines": lines,
            "dependency_cache": [{"name": LAUNCHER, "type": "TEXT", "implicit": 1}],
            "latency": 0,
            "is_mpe": 0,
            "minimum_live_version": "",
            "minimum_max_version": "",
            "platform_compatibility": 0,
            "autosave": 0,
            # As Live's own "Max Audio Effect" template has it: the device's
            # type again (amxdtype: "aaaa" as a number), files beside it.
            "project": {"version": 1, "amxdtype": int.from_bytes(AUDIO_EFFECT, "big"), "readonly": 0,
                        "devpathtype": 0, "devpath": ".", "autoorganize": 1, "hideprojectwindow": 1,
                        "showdependencies": 1, "autolocalize": 0, "contents": {"patchers": {}}, "layout": {},
                        "searchpath": {}, "detailsvisible": 0, "sortmode": 0, "viewmode": 0},
            "description": "Version control for this Live project: what changed, commit, history and branches.",
            "tags": "ableton commit version control",
        }
    }


def amxd(patch: dict | None = None, kind: bytes = AUDIO_EFFECT) -> bytes:
    """An unfrozen Max for Live device: "ampf", its type, an empty "meta"
    chunk, then "ptch" with the patcher as JSON."""
    body = json.dumps(patch or patcher(), indent="\t").encode() + b"\n\x00"
    return (b"ampf" + struct.pack("<I", 4) + kind + b"meta" + struct.pack("<I", 4) + struct.pack("<I", 0)
            + b"ptch" + struct.pack("<I", len(body)) + body)


def read_amxd(data: bytes) -> tuple[bytes, dict]:
    """The type and patcher of an unfrozen device (for checks and tests)."""
    if data[:4] != b"ampf":
        raise ValueError("not a Max for Live device")
    kind = data[8:12]
    i = 12
    while i < len(data):
        tag, n = data[i : i + 4], struct.unpack("<I", data[i + 4 : i + 8])[0]
        chunk = data[i + 8 : i + 8 + n]
        if tag == b"ptch":
            return kind, json.loads(chunk.rstrip(b"\x00").decode())
        i += 8 + n
    raise ValueError("no patcher in the device")


def user_library() -> str:
    """Live's User Library where Live puts it by default."""
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        return os.path.join(home, "Documents", "Ableton", "User Library")
    return os.path.join(home, "Music", "Ableton", "User Library")


def default_folder() -> str:
    return os.path.join(user_library(), "Presets", "Audio Effects", "Max Audio Effect", "Ableton Commit")


def acm_path() -> str:
    """This acm, as a path Live can start (the script that runs us, else the
    one on PATH)."""
    me = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else ""
    base = os.path.basename(me).lower()
    if base in ("acm", "acm.exe") and os.path.isfile(me):
        return me
    return shutil.which("acm") or ""


def install(folder: str = "", acm: str = "") -> dict:
    """Writes the device, its launcher and help page into folder (default:
    the User Library's Max Audio Effect presets), and where acm is."""
    folder = os.path.abspath(folder or default_folder())
    os.makedirs(folder, exist_ok=True)
    src = resources.files(__name__)
    for name in (LAUNCHER, HELP):
        with open(os.path.join(folder, name), "wb") as f:
            f.write((src / name).read_bytes())
    with open(os.path.join(folder, DEVICE_NAME), "wb") as f:
        f.write(amxd())
    acm = acm or acm_path()
    with open(os.path.join(folder, PATH_FILE), "w", encoding="utf-8") as f:
        json.dump({"acm": acm}, f, indent=2)
    return {"folder": folder, "device": os.path.join(folder, DEVICE_NAME), "acm": acm,
            "files": sorted([DEVICE_NAME, LAUNCHER, HELP, PATH_FILE])}
