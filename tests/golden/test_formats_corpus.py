# Ported from R3V internal/formats/corpus_test.go: R3V's stored formats
# (upstream/r3v/testdata/formats), and what a reader must get from each.
import hashlib
import io
import json

import pytest

from abletoncommit.store import blob, chunk
from abletoncommit.store import manifest as mf
from abletoncommit.store.tree import parse_tree

from ..conftest import UPSTREAM

DIR = UPSTREAM / "testdata" / "formats"


def _corpus() -> dict:
    p = DIR / "cases.json"
    if not p.exists():
        pytest.skip("upstream/r3v submodule not checked out")
    return json.loads(p.read_text(encoding="utf-8"))


def read(name: str) -> bytes:
    return (DIR / name).read_bytes()


def _cases(kind: str):
    try:
        return [pytest.param(c, id=c["name"]) for c in _corpus()[kind]]
    except pytest.skip.Exception:
        return []


def test_corpus_not_empty():
    c = _corpus()
    assert c["records"] and c["trees"] and c["blobs"]


@pytest.mark.parametrize("rc", _cases("records"))
def test_record(rc):
    data = read(rc["file"])
    if not rc["ok"]:
        want = {
            "newer": lambda e: isinstance(e, mf.NewerFormatError),
            "hash": lambda e: "content hash" in str(e),
            "not_a_record": lambda e: "not a version record" in str(e),
        }[rc["error"]]
        with pytest.raises(Exception) as ei:
            mf.parse(rc["id"], data)
        assert want(ei.value), f"want {rc['error']}, got {ei.value}"
        return
    m = mf.parse(rc["id"], data)
    e = rc["expect"]
    actor = m.actor.to_json() if m.actor else None
    want_actor = {k: v for k, v in (e["actor"] or {}).items() if v} or None
    assert (m.version, m.parents or [], m.author, m.author_id, m.time) == (
        e["version"], e["parents"] or [], e["author"], e["author_id"], e["time"])
    assert (mf.title(m.message), mf.details(m.message), m.branch) == (e["title"], e["details"], e["branch"])
    assert (m.file_count, m.total_size, m.tree, len(m.external or [])) == (
        e["files"], e["size"], e["tree"], len(e["external"] or []))
    assert actor == want_actor
    # And it writes back byte for byte.
    assert m.encode() == data


@pytest.mark.parametrize("tc", _cases("trees"))
def test_tree(tc):
    data = read(tc["file"])
    if not tc["ok"]:
        with pytest.raises(ValueError) as ei:
            parse_tree(tc["hash"], data)
        assert (tc["error"] == "hash") == ("content hash" in str(ei.value))
        return
    entries = parse_tree(tc["hash"], data)
    got = [{"kind": "d" if e.dir else "f", "name": e.name, "hash": e.hash, "size": e.size} for e in entries]
    assert got == [{**w, "size": w.get("size", 0)} for w in tc.get("entries") or []]


def _read_blob(bc) -> bytes:
    """A stored file as R3V reads it: its blob, and a chunk list's pieces in
    order, each checked against its hash."""
    rc, is_list = blob.open_blob(io.BytesIO(read(bc["file"])))
    data = rc.read()
    if not is_list:
        return data
    lst = chunk.parse(data)
    if len(lst.pieces) != len(bc["pieces"]):
        raise ValueError(f"{len(lst.pieces)} pieces, the corpus lists {len(bc['pieces'])}")
    out = bytearray()
    for i, p in enumerate(lst.pieces):
        piece = blob.decode_bytes(read(bc["pieces"][i]))
        if hashlib.sha256(piece).hexdigest() != p.hash or len(piece) != p.size:
            raise ValueError(f"piece {i} isn't what the list says")
        out += piece
    return bytes(out)


@pytest.mark.parametrize("bc", _cases("blobs"))
def test_blob(bc):
    if not bc["ok"]:
        with pytest.raises(Exception) as ei:
            _read_blob(bc)
        assert (bc["error"] == "newer") == isinstance(ei.value, blob.NewerFormatError)
        return
    got = _read_blob(bc)
    assert got == read(bc["contents"])
    assert hashlib.sha256(got).hexdigest() == bc["hash"]
