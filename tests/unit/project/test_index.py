# The index file: R3V's index.bin format, both ways.
import os

from hypothesis import given, settings
from hypothesis import strategies as st

from abletoncommit.project.index import MAGIC, Entry, Index, decode, encode

from ...conftest import hash_of


def test_round_trip(tmp_path):
    ix = Index(str(tmp_path / "index.bin"))
    p = tmp_path / "kick.wav"
    p.write_bytes(b"kick")
    ix.record(str(p), "Samples/kick.wav", hash_of("kick"), 0)
    assert ix.dirty
    ix.save()
    back = Index.load(str(tmp_path))
    e = back.entries["Samples/kick.wav"]
    assert e.size == 4 and e.hash == hash_of("kick") and e.object_size() == 4
    st = os.stat(p)
    assert back.cached("Samples/kick.wav", 4, st.st_mtime_ns) == (hash_of("kick"), 4)
    assert back.cached("Samples/kick.wav", 5, st.st_mtime_ns) is None
    back.forget("Samples/kick.wav")
    assert back.dirty and back.cached("Samples/kick.wav", 4, st.st_mtime_ns) is None


def test_damaged_is_empty(tmp_path):
    (tmp_path / "index.bin").write_bytes(MAGIC + b"\xff\xff\xff")
    assert Index.load(str(tmp_path)).entries == {}
    (tmp_path / "index.bin").write_bytes(b"not an index")
    assert Index.load(str(tmp_path)).entries == {}


def test_not_a_hash_is_skipped():
    assert decode(encode({"a": Entry(1, 2, "nope")})) == {}


@settings(max_examples=200, deadline=None)
@given(st.dictionaries(st.text(st.characters(blacklist_categories=("Cs",)), min_size=1, max_size=30),
                       st.tuples(st.integers(-(2**62), 2**62), st.integers(-(2**62), 2**62),
                                 st.integers(0, 2**40), st.binary(min_size=32, max_size=32)), max_size=10))
def test_encode_decode(entries):
    es = {k: Entry(s, m, h.hex(), o) for k, (s, m, o, h) in entries.items()}
    assert decode(encode(es)) == es
