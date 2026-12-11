# Ported from R3V internal/manifest/manifest_test.go and restore_test.go,
# plus Go's own encodings from the golden file.
import json

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from abletoncommit import gojson
from abletoncommit.store import manifest as mf
from abletoncommit.store.manifest import FORMAT, Actor, FileEntry, Manifest

from ...conftest import hash_of


def test_record():
    m = Manifest(version=FORMAT, parents=[], author="yi", time="2026-01-01T00:00:00Z", message="m",
                 branch="idea", tree=hash_of("tree"), file_count=3, total_size=42)
    data = m.seal()
    got = mf.parse(m.id, data)
    assert (got.tree, got.file_count, got.total_size, got.files, got.branch) == (m.tree, 3, 42, None, "idea")
    # A record must name its tree.
    none = Manifest(version=FORMAT, parents=[])
    d = none.seal()
    with pytest.raises(ValueError):
        mf.parse(none.id, d)
    # Newer formats are refused.
    d2 = data.replace(b'"version": 2', b'"version": 3', 1)
    with pytest.raises(mf.NewerFormatError):
        mf.parse(mf.id_of(d2), d2)
    # Its id must match.
    with pytest.raises(ValueError):
        mf.parse(hash_of("other"), data)


def test_no_actor_encodes_as_before():
    """A version without an actor encodes exactly as before actors were
    added: the ids of every version already made must not change."""
    before = ('{\n  "version": 2,\n  "parents": [\n    "148de9c5a7a44d19e56cd9ae1a554bf67847afb0c58f6e12fa29ac7ddfca9940"\n  ],\n'
              '  "author": "Mia",\n  "author_id": "m1",\n  "time": "2026-10-10T08:00:00Z",\n  "message": "Title\\n\\nDetails",\n'
              '  "branch": "main",\n  "files": 3,\n  "size": 42,\n'
              '  "tree": "e3b98a4da31a127d4bde6e43033f66ba274cab0eb7eb1c70ec41402bf6273dd8"\n}\n')
    id = "c0a5c8dea520cbe24cf953f81d4b289b664d754825ecba81ca56be2f1baee4b6"
    for a in (None, Actor()):  # an empty actor is none
        m = Manifest(version=2, parents=[hash_of("p")], author="Mia", author_id="m1", time="2026-10-10T08:00:00Z",
                     message="Title\n\nDetails", branch="main", file_count=3, total_size=42, tree=hash_of("t"), actor=a)
        assert m.seal().decode() == before and m.id == id
    got = mf.parse(id, before.encode())
    assert got.actor is None


def test_title_and_details():
    msg = mf.message(" Fix the renderer ", "", "Lights were too bright.\n\nSee issue 4.")
    assert msg == "Fix the renderer\n\nLights were too bright.\n\nSee issue 4."
    assert mf.title(msg) == "Fix the renderer"
    assert mf.details(msg) == "Lights were too bright.\n\nSee issue 4."
    assert mf.title("one line") == "one line" and mf.details("one line") == ""
    assert mf.title("a\r\nb") == "a" and mf.details("a\r\nb") == "b"


def test_actor_round_trip():
    a = Actor(kind=mf.ACTOR_AGENT, tool="claude-code", model="opus", session="s1")
    m = Manifest(version=FORMAT, parents=[], author="yi", time="2026-01-01T00:00:00Z", message="m",
                 tree=hash_of("tree"), actor=a)
    data = m.seal().decode()
    assert '"actor": {' in data and '"tool": "claude-code"' in data
    assert mf.parse(m.id, data.encode()).actor == a
    # Only what is known is written.
    m.actor = Actor(kind=mf.ACTOR_AGENT, tool="claude-code")
    data = m.seal().decode()
    assert "model" not in data and "session" not in data


def test_go_encodings(formats):
    """Each record encodes byte for byte as Go's, with the same id."""
    for case in formats["manifests"]:
        g = case["manifest"]
        actor = Actor(**g["actor"]) if g["actor"] is not None else None
        ext = [FileEntry(**e) for e in g["external"]] if g["external"] is not None else None
        m = Manifest(version=g["version"], parents=g["parents"], author=g["author"], author_id=g["author_id"],
                     time=g["time"], message=g["message"], branch=g["branch"], actor=actor,
                     file_count=g["file_count"], total_size=g["total_size"], tree=g["tree"], external=ext,
                     packs=g["packs"], missing=g["missing"])
        assert m.seal().decode() == case["encoded"], case["name"]
        assert m.id == case["id"]
        assert mf.parse(case["id"], case["encoded"].encode()).id == case["id"]
        assert mf.restore(case["id"], case["encoded"].encode()) == (case["encoded"].encode(), True)


def _record():
    return Manifest(version=FORMAT, parents=[hash_of("parent")], author="yi", author_id="a1",
                    time="2026-10-10T12:37:43Z", message='Add rules <and> "notes" & more\n\nDetails.', branch="main",
                    actor=Actor(kind="agent", tool="claude-code"), tree=hash_of("tree"), file_count=21,
                    total_size=51969, external=[FileEntry("C:/Samples/kick.wav", hash_of("kick"), 4)],
                    packs=["Core Library"])


def test_restore():
    """A record a code formatter laid out again comes back byte for byte;
    one whose values changed doesn't."""
    m = _record()
    data = m.seal().decode()
    compact = json.dumps(json.loads(data), separators=(",", ":"), ensure_ascii=False)
    joined = data.replace('[\n    "' + hash_of("parent") + '"\n  ]', '["' + hash_of("parent") + '"]', 1)
    assert joined != data, "the test's reformatting didn't apply"
    laid_out = {
        "joined": joined,
        "tabs": data.replace("  ", "\t"),
        "crlf": data.replace("\n", "\r\n"),
        "compact": compact,
        "no end": data.rstrip("\n"),
        # What it doesn't know is dropped: the id proves what is left is the record.
        "extra field": data.replace('"main"', '"main", "extra": 1', 1),
        "other case": data.replace('"author_id"', '"Author_ID"', 1),
    }
    for name, text in laid_out.items():
        got, ok = mf.restore(m.id, text.encode())
        assert ok and got == data.encode(), f"{name}: not restored"
    changed = {
        "value": data.replace("51969", "51970", 1),
        "other": data.replace('"main"', '"idea"', 1),
        "junk": "not json",
        "float": data.replace("51969", "51969.0", 1),
        "wrong type": data.replace('"main"', "7", 1),
    }
    for name, text in changed.items():
        _, ok = mf.restore(m.id, text.encode())
        assert not ok, f"{name}: taken as the same record"


def test_objects_and_file_map():
    m = Manifest(files=[FileEntry("a", hash_of("a"), 1)], external=[FileEntry("/x", hash_of("x"), 2)])
    assert m.objects() == [hash_of("a"), hash_of("x")]
    assert m.file_map()["a"].size == 1


@settings(max_examples=300, deadline=None)
@given(st.text())
def test_gojson_quote_is_valid_json(s):
    """Whatever Go-style escaping writes reads back as the same string."""
    assert json.loads(gojson.quote(s)) == s


def test_gojson_escapes_like_go():
    assert gojson.quote("<a> & b\u2028\u2029") == '"\\u003ca\\u003e \\u0026 b\\u2028\\u2029"'
    assert gojson.quote("\x00\x1f\x7f\b\f\t") == '"\\u0000\\u001f\x7f\\b\\f\\t"'
    assert gojson.marshal_indent({"a": [], "b": {}, "c": None, "d": [1, True]}) == (
        '{\n  "a": [],\n  "b": {},\n  "c": null,\n  "d": [\n    1,\n    true\n  ]\n}')
    assert gojson.marshal({"a": [1, "x"], "b": None}) == '{"a":[1,"x"],"b":null}'
    with pytest.raises(TypeError):
        gojson.marshal_indent(object())
