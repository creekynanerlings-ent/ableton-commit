# Ported from R3V internal/store (store_test.go, copy_test.go, replace_test.go).
import hashlib
import io
import os
import stat
import sys
import threading
import time

import pytest

from abletoncommit.store import store as st
from abletoncommit.store.store import Store


def test_put_is_content_addressed_and_idempotent(tmp_path):
    s = Store.open(str(tmp_path))
    h1, n = s.put(io.BytesIO(b"kick"))
    assert n == 4
    h2, _ = s.put(io.BytesIO(b"kick"))
    assert h1 == h2 and s.has(h1)
    assert h1 == hashlib.sha256(b"kick").hexdigest()
    assert s.read(h1) == b"kick"
    assert os.listdir(tmp_path / "tmp") == [], "temp files left behind"


def test_export_and_hash_file(tmp_path):
    s = Store.open(str(tmp_path / "objects"))
    h, _ = s.put(io.BytesIO(b"snare"))
    dst = tmp_path / "out" / "a" / "snare.wav"
    s.export(h, str(dst))
    assert st.hash_file(str(dst)) == (h, 5)
    with pytest.raises(ValueError):
        s.open_object("nope")
    with pytest.raises(st.ObjectNotFound):
        s.open_object("0" * 64)


def test_has_and_list(tmp_path):
    s = Store.open(str(tmp_path))
    assert not s.has("nope") and not s.has("0" * 64)
    a = s.put_bytes(b"a")
    b = s.put_bytes(b"bb")
    (tmp_path / "ab").mkdir(exist_ok=True)
    (tmp_path / "ab" / "not-a-hash").write_bytes(b"")
    assert s.list() == {a: 1, b: 2}


def test_put_file(tmp_path):
    s = Store.open(str(tmp_path / "o"))
    p = tmp_path / "f.wav"
    p.write_bytes(b"x" * 3000)
    h, n = s.put_file(str(p))
    assert n == 3000 and s.read(h) == b"x" * 3000


def test_copy_atomic(tmp_path):
    """A copy is a new file: the content, written now, writable, whatever the
    source's time and read-only mark; nothing left beside it."""
    src = tmp_path / "src.bin"
    src.write_bytes(b"content")
    old = time.time() - 48 * 3600
    os.utime(src, (old, old))
    os.chmod(src, 0o444)
    try:
        dst = tmp_path / "out" / "dst.bin"
        dst.parent.mkdir()
        dst.write_bytes(b"old")
        st.copy_atomic(str(src), str(dst))
        assert dst.read_bytes() == b"content"
        info = os.stat(dst)
        assert time.time() - info.st_mtime < 3600
        assert info.st_mode & stat.S_IWUSR
        assert os.listdir(dst.parent) == ["dst.bin"], "left beside it"
    finally:
        os.chmod(src, 0o644)


def test_replace_retries(tmp_path):
    """A file another program holds for a moment, or marks read-only, is
    still replaced and removed."""
    dst = tmp_path / "kick.wav"
    dst.write_bytes(b"old")
    held = open(dst, "rb")  # on Windows: blocks replacing it
    threading.Timer(0.15, held.close).start()
    st.write_atomic(str(dst), io.BytesIO(b"new"))
    assert dst.read_bytes() == b"new"
    os.chmod(dst, 0o444)
    st.write_atomic(str(dst), b"newer")
    assert dst.read_bytes() == b"newer"
    os.chmod(dst, 0o444)
    st.remove(str(dst))
    start = time.monotonic()
    with pytest.raises(FileNotFoundError):
        st.remove(str(dst))
    assert time.monotonic() - start < 1


def test_retry_gives_up(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "RETRY_FOR", 0.05)
    calls = []

    def op():
        calls.append(1)
        raise PermissionError("held")

    with pytest.raises(PermissionError):
        st._retry(str(tmp_path / "x"), op)
    assert len(calls) > 1


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows locks open files")
@pytest.mark.windows
def test_windows_sharing_violation_retried(tmp_path):
    import msvcrt

    dst = tmp_path / "held.wav"
    dst.write_bytes(b"old")
    f = open(dst, "r+b")
    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)

    def release():
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        f.close()

    threading.Timer(0.2, release).start()
    st.write_atomic(str(dst), b"new")
    assert dst.read_bytes() == b"new"
