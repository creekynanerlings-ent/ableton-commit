# Ported from R3V internal/blob/blob_test.go, plus decoding Go's blobs.
import base64
import hashlib
import io
import os

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from abletoncommit.store import blob
from abletoncommit.store.blob import MAGIC


def round_trip(tmp_path, name: str, content: bytes) -> blob.Encoded:
    p = tmp_path / name
    p.write_bytes(content)
    h = hashlib.sha256(content).hexdigest()
    e = blob.encode(str(p), h, str(tmp_path / "tmp"))
    stored = open(e.path, "rb").read()
    assert hashlib.sha256(stored).hexdigest() == e.sha256 and len(stored) == e.size, f"{name}: wrong size or sha"
    back = blob.new_reader(io.BytesIO(stored)).read()
    assert back == content, f"{name}: round trip differs"
    return e


def test_compresses_what_shrinks(tmp_path):
    scene = b"--- !u!1 &123456\nGameObject:\n  m_Name: Cube\n  m_IsActive: 1\n" * 20000
    e = round_trip(tmp_path, "Main.unity", scene)
    assert e.encoded and e.temp and e.size <= len(scene) // 5
    e.remove()
    assert not os.path.exists(e.path), "temporary file left"


def test_keeps_what_does_not(tmp_path):
    noise = os.urandom(3 << 20)
    for name in ("noise.bin", "photo.png"):
        e = round_trip(tmp_path, name, noise)
        assert not e.encoded and not e.temp, f"{name}: random bytes should go as they are"
    assert not round_trip(tmp_path, "tiny.txt", b"hi").encoded


def test_als_goes_as_it_is(tmp_path):
    # Live's sets are gzip already: never tried.
    e = round_trip(tmp_path, "Song.als", b"<Ableton/>\n" * 1000)
    assert not e.encoded


def test_file_starting_with_magic(tmp_path):
    tricky = MAGIC + b"z" + os.urandom(100)
    assert round_trip(tmp_path, "tricky.bin", tricky).encoded, "should be stored behind the header"
    round_trip(tmp_path, "tricky2.txt", MAGIC + b"z" + b"a" * 10000)


def test_old_blobs():
    # Blobs from before compression read as they are.
    for old in (b"", b"x", b"plain contents of a file"):
        assert blob.new_reader(io.BytesIO(old)).read() == old


def test_bytes():
    noise = os.urandom(5000)
    level = b"level " * 2000
    for b in (b"", b"hi", noise, level, MAGIC + b"z" + noise):
        enc = blob.encode_bytes(b)
        assert blob.decode_bytes(enc) == b
        assert blob.new_reader(io.BytesIO(enc)).read() == b, "stream differs"
    assert len(blob.encode_bytes(level)) <= 1000, "should compress"


def test_chunk_list_blob():
    text = b"r3v-chunks 1 fastcdc-gear 1 2 3\n"
    b = blob.chunk_list(text)
    assert blob.is_chunk_list(b[:16]) and not blob.is_chunk_list(MAGIC + b"z")
    with pytest.raises(blob.ChunkListError):
        blob.new_reader(io.BytesIO(b))
    with pytest.raises(blob.ChunkListError):
        blob.decode_bytes(b)
    rc, is_list = blob.open_blob(io.BytesIO(b))
    assert is_list and rc.read() == text
    assert blob.read_chunk_list(b) == text


def test_unknown_mode_is_newer_format():
    with pytest.raises(blob.NewerFormatError):
        blob.decode_bytes(MAGIC + b"q" + b"data")
    with pytest.raises(blob.NewerFormatError):
        blob.open_blob(io.BytesIO(MAGIC + b"q" + b"data"))


def test_reads_go_blobs(formats):
    """Blobs Go wrote decode to their contents, as bytes and as a stream."""
    for case in formats["blobs"]:
        contents = base64.b64decode(case["contents"])
        b = base64.b64decode(case["blob"])
        if case["name"] == "chunks":
            assert blob.read_chunk_list(b) == contents
            continue
        assert blob.decode_bytes(b) == contents, case["name"]
        assert blob.new_reader(io.BytesIO(b)).read() == contents, case["name"]


@settings(max_examples=200, deadline=None)
@given(st.binary(max_size=4096) | st.binary(max_size=64).map(lambda b: b * 100) | st.binary().map(lambda b: MAGIC + b))
def test_bytes_round_trip(b):
    enc = blob.encode_bytes(b)
    assert blob.decode_bytes(enc) == b
    assert blob.new_reader(io.BytesIO(enc)).read() == b
