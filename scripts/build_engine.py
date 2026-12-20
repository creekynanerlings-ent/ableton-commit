"""Builds the engine the plugin carries: acm and everything it needs (Python,
numpy, zstandard, the app's page) as one folder, with PyInstaller.

    uv run python scripts/build_engine.py            # -> build/engine/acm/
    uv run python scripts/build_engine.py --check    # and run it once

The plugin's CMake build copies build/engine/acm into the .vst3 bundle.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "build", "engine")


def build() -> str:
    work = os.path.join(ROOT, "build", "pyinstaller")
    shutil.rmtree(os.path.join(OUT, "acm"), ignore_errors=True)
    subprocess.run([
        sys.executable, "-m", "PyInstaller", os.path.join(ROOT, "scripts", "acm_entry.py"),
        "--name", "acm", "--onedir", "--noconfirm", "--clean", "--console", "--log-level", "WARN",
        "--distpath", OUT, "--workpath", work, "--specpath", work,
        "--collect-data", "abletoncommit",  # the app's page, the device files
        "--collect-submodules", "abletoncommit",
        "--exclude-module", "tkinter", "--exclude-module", "PyInstaller",
    ], check=True, cwd=ROOT)
    exe = os.path.join(OUT, "acm", "acm.exe" if sys.platform == "win32" else "acm")
    if not os.path.isfile(exe):
        raise SystemExit(f"no engine at {exe}")
    return exe


def check(exe: str) -> None:
    """The engine runs on its own: its version, and its page is inside."""
    out = subprocess.run([exe, "version", "--json"], capture_output=True, text=True, timeout=120, check=True)
    v = json.loads(out.stdout)
    assert v["ok"], v
    web = os.path.join(OUT, "acm", "_internal", "abletoncommit", "server", "web", "index.html")
    assert os.path.isfile(web), f"the page is missing: {web}"
    print(f"engine ok: acm {v['result']['version']} ({exe})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    exe = build()
    if a.check:
        check(exe)
