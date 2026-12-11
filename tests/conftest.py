import hashlib
import json
import os
import shutil
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden"
UPSTREAM = ROOT / "upstream" / "r3v"


def stream(seed: str, n: int) -> bytes:
    """n bytes of SHA-256(seed || counter), counter big-endian: the test data
    upstream/r3v/tools/pyport cuts for the golden file."""
    out = bytearray()
    i = 0
    s = seed.encode()
    while len(out) < n:
        out += hashlib.sha256(s + struct.pack(">Q", i)).digest()
        i += 1
    return bytes(out[:n])


def hash_of(s: str | bytes) -> str:
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).hexdigest()


@pytest.fixture(scope="session")
def formats() -> dict:
    with open(GOLDEN / "formats.json", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="session")
def r3v_binary() -> str:
    """The Go r3v built from the submodule (tests/oracle); skips without it."""
    exe = os.environ.get("R3V_BIN") or shutil.which("r3v") or str(UPSTREAM / "dist" / "bin" / "r3v")
    if not os.path.exists(exe):
        pytest.skip("Go r3v not built (set R3V_BIN)")
    return exe
