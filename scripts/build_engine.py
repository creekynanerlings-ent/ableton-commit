"""Builds the engine the plugin carries: dcm and everything it needs (Python,
numpy, zstandard, FastAPI and Uvicorn, the app's page) as one folder, with
PyInstaller.

    uv run python scripts/build_engine.py            # -> build/engine/dcm/
    uv run python scripts/build_engine.py --check    # and run it, and its server, once

The plugin's CMake build copies build/engine/dcm into the .vst3 bundle.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "build", "engine")


def build() -> str:
    work = os.path.join(ROOT, "build", "pyinstaller")
    shutil.rmtree(os.path.join(OUT, "dcm"), ignore_errors=True)
    subprocess.run([
        sys.executable, "-m", "PyInstaller", os.path.join(ROOT, "scripts", "dcm_entry.py"),
        "--name", "dcm", "--onedir", "--noconfirm", "--clean", "--console", "--log-level", "WARN",
        "--distpath", OUT, "--workpath", work, "--specpath", work,
        "--collect-data", "dawcommit",  # the app's page
        "--collect-submodules", "dawcommit",
        "--collect-submodules", "uvicorn",  # (it loads its loop and protocol modules by name)
        "--exclude-module", "tkinter", "--exclude-module", "PyInstaller",
        # Dev tools Pydantic can plug into (pydantic.mypy, hypothesis): not for the engine.
        "--exclude-module", "mypy", "--exclude-module", "hypothesis", "--exclude-module", "ast_serialize",
    ], check=True, cwd=ROOT)
    exe = os.path.join(OUT, "dcm", "dcm.exe" if sys.platform == "win32" else "dcm")
    if not os.path.isfile(exe):
        raise SystemExit(f"no engine at {exe}")
    return exe


def check(exe: str) -> None:
    """The engine runs on its own: its version, and its page is inside."""
    out = subprocess.run([exe, "version", "--json"], capture_output=True, text=True, timeout=120, check=True)
    v = json.loads(out.stdout)
    assert v["ok"], v
    web = os.path.join(OUT, "dcm", "_internal", "dawcommit", "server", "web", "index.html")
    assert os.path.isfile(web), f"the page is missing: {web}"
    check_server(exe)
    print(f"engine ok: dcm {v['result']['version']} ({exe})")


def check_server(exe: str) -> None:
    """The frozen engine serves: started as the plug-in starts it, it writes
    its card and proves it holds the token (GET /api/hello), and answers the
    API with it. A module left out of the build shows up here, not in Live."""
    with tempfile.TemporaryDirectory() as config:
        env = dict(os.environ, DCM_CONFIG_DIR=config)
        proc = subprocess.Popen([exe, "serve", "--port", "0", "--idle-exit", "30"], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            card_file = os.path.join(config, "engine.json")
            for _ in range(200):
                if os.path.isfile(card_file) or proc.poll() is not None:
                    break
                time.sleep(0.1)
            assert os.path.isfile(card_file), f"the engine didn't start: {proc.stdout.read() if proc.poll() is not None else ''}"
            with open(card_file) as f:
                card = json.load(f)
            base = f"http://127.0.0.1:{card['port']}"
            nonce = os.urandom(16).hex()
            with urllib.request.urlopen(f"{base}/api/hello?nonce={nonce}", timeout=10) as r:
                proof = json.load(r)["result"]["proof"]
            assert proof == hmac.new(card["token"].encode(), nonce.encode(), hashlib.sha256).hexdigest(), "wrong proof"
            req = urllib.request.Request(f"{base}/api/version", headers={"X-DCM-Token": card["token"]})
            with urllib.request.urlopen(req, timeout=10) as r:
                assert json.load(r)["ok"]
            with urllib.request.urlopen(f"{base}/", timeout=10) as r:
                assert b"<html" in r.read().lower()
        finally:
            proc.terminate()
            proc.wait(10)
    print("engine's server ok")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    exe = build()
    if a.check:
        check(exe)
