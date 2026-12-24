"""Builds the engine the plugin carries: dcm and everything it needs (Python,
numpy, zstandard, FastAPI and Uvicorn, the app's page) as one folder, with
PyInstaller.

    uv run python scripts/build_engine.py                  # this computer's chip
    uv run python scripts/build_engine.py --arch x86_64    # a Mac: the Intel engine
    uv run python scripts/build_engine.py --check          # and run it, and its server, once

On a Mac it goes to build/engine/<arm64|x86_64>/dcm: the plug-in is
Universal and carries both, running the one for the Mac's chip. numpy,
pydantic-core and the rest come built for one chip, so each engine is built
by a Python for that chip: the Intel one by an Intel Python (which an Apple
Silicon Mac runs under Rosetta), with its packages in .venv-x86_64. On
Windows it goes to build/engine/dcm.

The plugin's CMake build copies them into the .vst3 bundle.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINES = os.path.join(ROOT, "build", "engine")
MAC_ARCHS = ("arm64", "x86_64")
INTEL_PYTHON = "cpython-3.12-macos-x86_64-none"


def machine() -> str:
    """The chip this Python runs on (x86_64 under Rosetta, too)."""
    m = platform.machine()
    return "arm64" if m in ("arm64", "aarch64") else m


def out_dir(arch: str) -> str:
    """Where the engine for arch goes (its folder holds dcm/)."""
    return os.path.join(ENGINES, arch) if sys.platform == "darwin" else ENGINES


def build(arch: str) -> str:
    out = out_dir(arch)
    work = os.path.join(ROOT, "build", "pyinstaller", arch)
    shutil.rmtree(os.path.join(out, "dcm"), ignore_errors=True)
    subprocess.run([
        sys.executable, "-m", "PyInstaller", os.path.join(ROOT, "scripts", "dcm_entry.py"),
        "--name", "dcm", "--onedir", "--noconfirm", "--clean", "--console", "--log-level", "WARN",
        "--distpath", out, "--workpath", work, "--specpath", work,
        "--collect-data", "dawcommit",  # the app's page
        "--collect-submodules", "dawcommit",
        "--collect-submodules", "uvicorn",  # (it loads its loop and protocol modules by name)
        "--exclude-module", "tkinter", "--exclude-module", "PyInstaller",
        # Dev tools Pydantic can plug into (pydantic.mypy, hypothesis): not for the engine.
        "--exclude-module", "mypy", "--exclude-module", "hypothesis", "--exclude-module", "ast_serialize",
    ], check=True, cwd=ROOT)
    exe = os.path.join(out, "dcm", "dcm.exe" if sys.platform == "win32" else "dcm")
    if not os.path.isfile(exe):
        raise SystemExit(f"no engine at {exe}")
    return exe


def check_arch(folder: str, arch: str) -> None:
    """Every program and library in the engine is built for arch (a Mac):
    one built for the other chip would fail to load on some Macs."""
    wrong = []
    for d, _, files in os.walk(folder):
        for name in files:
            p = os.path.join(d, name)
            if os.path.islink(p) or not (name == "dcm" or name.endswith((".so", ".dylib")) or "Python" in name):
                continue
            r = subprocess.run(["lipo", "-archs", p], capture_output=True, text=True)
            if r.returncode != 0:  # (not Mach-O)
                continue
            if arch not in r.stdout.split():  # (system-style Universal files count)
                wrong.append(f"{os.path.relpath(p, folder)}: {r.stdout.strip()}")
    if wrong:
        raise SystemExit(f"built for the wrong chip (want {arch}):\n  " + "\n  ".join(wrong[:20]))
    print(f"engine's files are {arch}")


def check(exe: str, arch: str) -> None:
    """The engine runs on its own: its version, and its page is inside."""
    out = subprocess.run([exe, "version", "--json"], capture_output=True, text=True, timeout=120, check=True)
    v = json.loads(out.stdout)
    assert v["ok"], v
    web = os.path.join(os.path.dirname(exe), "_internal", "dawcommit", "server", "web", "index.html")
    assert os.path.isfile(web), f"the page is missing: {web}"
    check_server(exe)
    if sys.platform == "darwin":
        check_arch(os.path.dirname(exe), arch)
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


def build_with_intel_python(check_too: bool) -> None:
    """Runs this script again with an Intel Python (under Rosetta on an
    Apple Silicon Mac), its packages in .venv-x86_64, to build the Intel
    engine. uv fetches that Python and the Intel wheels."""
    if subprocess.run(["arch", "-x86_64", "/usr/bin/true"], capture_output=True).returncode != 0:
        raise SystemExit("building the Intel engine needs Rosetta: softwareupdate --install-rosetta --agree-to-license")
    env = dict(os.environ, UV_PROJECT_ENVIRONMENT=os.path.join(ROOT, ".venv-x86_64"))
    env.pop("VIRTUAL_ENV", None)
    cmd = ["uv", "run", "--python", INTEL_PYTHON, "python", os.path.abspath(__file__), "--arch", "x86_64"]
    subprocess.run(cmd + (["--check"] if check_too else []), check=True, cwd=ROOT, env=env)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--arch", choices=MAC_ARCHS, help="a Mac: which chip's engine (default: this one's)")
    a = ap.parse_args()
    arch = a.arch or machine()
    if a.arch and sys.platform != "darwin":
        raise SystemExit("--arch is for a Mac: elsewhere the engine is built for this computer")
    if arch != machine():
        if arch != "x86_64":
            raise SystemExit(f"this {machine()} Python can't build the {arch} engine: run it on an Apple Silicon Mac")
        build_with_intel_python(a.check)
    else:
        exe = build(arch)
        if a.check:
            check(exe, arch)
