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


@pytest.fixture(autouse=True)
def _own_settings(tmp_path_factory, monkeypatch):
    """Tests keep the app's settings (its list of projects) to themselves."""
    monkeypatch.setenv("DCM_CONFIG_DIR", str(tmp_path_factory.mktemp("dcm-config")))


@pytest.fixture(autouse=True)
def _commit_at_once(monkeypatch):
    """Commits don't wait for sets just written to settle (test_settle checks that)."""
    from dawcommit.project.commit import CommitMixin

    monkeypatch.setattr(CommitMixin, "SETTLE_QUIET", 0.0)


@pytest.fixture(scope="session")
def formats() -> dict:
    with open(GOLDEN / "formats.json", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="session")
def r3v_binary() -> str:
    """The Go r3v built from the submodule (tests/oracle); skips without it."""
    exe = os.environ.get("R3V_BIN") or ""
    for cand in (exe, str(ROOT / "bin" / "r3v"), str(ROOT / "bin" / "r3v.exe"), shutil.which("r3v") or ""):
        if cand and os.path.exists(cand):
            exe = cand
            break
    if not exe or not os.path.exists(exe):
        pytest.skip("Go r3v not built (set R3V_BIN)")
    return exe


# --- projects (as R3V's internal/project tests make them) ---

LIVE = UPSTREAM / "testdata" / "live"


def write(root, rel: str, content) -> None:
    p = os.path.join(str(root), *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(content.encode() if isinstance(content, str) else content)


def read(root, rel: str) -> str:
    with open(os.path.join(str(root), *rel.split("/")), "rb") as f:
        return f.read().decode()


def tree_files(root) -> dict[str, str]:
    """Every file under root but .r3v, path -> sha256."""
    out = {}
    root = str(root)
    for d, dirs, files in os.walk(root):
        if ".r3v" in dirs:
            dirs.remove(".r3v")
        for name in files:
            p = os.path.join(d, name)
            out[os.path.relpath(p, root).replace(os.sep, "/")] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    return out


@pytest.fixture
def new_project(tmp_path):
    """An Ableton project folder like R3V's tests' newProject: Song.als (the
    v2 sample set), its samples, Ableton Project Info and Live's litter."""
    if not LIVE.exists():
        pytest.skip("upstream/r3v submodule not checked out")

    def make(name: str = "Song Project") -> str:
        dst = tmp_path / name
        dst.mkdir(parents=True)
        shutil.copy(LIVE / "SampleAbletonProject_v2.als", dst / "Song.als")
        shutil.copytree(LIVE / "Samples", dst / "Samples")
        shutil.copytree(LIVE / "Ableton Project Info", dst / "Ableton Project Info")
        (dst / "Backup").mkdir()
        (dst / "Backup" / "Song [old].als").write_bytes(b"x")
        return str(dst)

    return make


@pytest.fixture
def repo(new_project, monkeypatch):
    from dawcommit.project import Repo

    monkeypatch.setenv("R3V_AUTHOR", "yi")
    return Repo.init(new_project())


def assert_clean(r) -> None:
    changes = r.status()
    assert changes == [], [(c.path, c.status) for c in changes]
