# Ported from R3V internal/xmltree/xmltree_test.go, plus Go RawToken
# behaviour the port has to match.
import gzip

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from abletoncommit.als import xmltree
from abletoncommit.als.xmltree import Node, parse, serialize

from ...conftest import UPSTREAM

LIVE = UPSTREAM / "testdata" / "live"


def fixtures():
    files = sorted(p for p in LIVE.rglob("*.als") if not p.name.startswith("MergeTest-"))
    if not files:
        pytest.skip("upstream/r3v submodule not checked out")
    return files


def test_round_trip_is_byte_exact():
    for path in fixtures():
        raw = gzip.decompress(path.read_bytes())
        out = serialize(parse(raw))
        if out != raw:
            i = next(i for i in range(min(len(out), len(raw))) if out[i] != raw[i])
            pytest.fail(f"{path.name}: differs at byte {i}\nwant: {raw[max(0, i-80):i+40]!r}\ngot:  {out[max(0, i-80):i+40]!r}")


def test_navigation():
    root = parse(b'<A><B Id="1"><C Value="x" /></B><B Id="2" /></A>')
    assert root.val("B/C") == "x"
    assert root.val("B/D", "def") == "def"
    assert root.val("B", "def") == "def"  # no Value attribute
    assert len(root.find_all("B")) == 2
    assert len(root.iter()) == 4
    assert [n.attr("Id") for n in root.iter("B")] == ["1", "2"]
    c = root.clone()
    c.children[0].set("Id", "9")
    assert root.children[0].attr("Id") == "1", "clone is shallow"


def test_attributes():
    n = Node("A")
    n.set("x", "1")
    n.set("y", "2")
    n.set("x", "3")
    assert n.attrs == [["x", "3"], ["y", "2"]]
    assert n.has("x") and not n.has("z") and n.attr("z") == "" and n.get("z") is None
    n.del_attr("x")
    n.del_attr("nope")
    assert n.attrs == [["y", "2"]]


def test_mutation():
    root = parse(b"<A><B/>\n<C/>\n</A>")
    b, c = root.children
    d = Node("D")
    assert root.replace(b, d) and d.tail == "\n" and root.index_of(b) == -1
    root.insert(0, b)
    root.append(Node("E"))
    assert [n.tag for n in root.children] == ["B", "D", "C", "E"]
    assert root.remove(c) and not root.remove(c)
    assert not root.replace(c, Node("F"))


def test_walk_skips_children():
    root = parse(b"<A><B><C/></B><D/></A>")
    seen = []
    root.walk(lambda n: seen.append(n.tag) or n.tag != "B")
    assert seen == ["A", "B", "D"]


def test_text_and_tail():
    root = parse(b"<A>one<B/>two<C/>three</A>")
    assert root.text == "one" and root.children[0].tail == "two" and root.children[1].tail == "three"


def test_go_rawtoken_rules():
    # Newlines and tabs in attribute values stay (expat would make them spaces).
    root = parse(b'<A v="a\nb\tc" w="x\r\ny" />')
    assert root.attr("v") == "a\nb\tc" and root.attr("w") == "x\ny"
    # Entities and character references.
    root = parse(b'<A v="&lt;&amp;&gt;&quot;&apos;&#65;&#x42;">&lt;t&gt;</A>')
    assert root.attr("v") == "<&>\"'AB" and root.text == "<t>"
    # Comments, PIs, directives and CDATA.
    root = parse(b'<?xml version="1.0"?><!DOCTYPE A><!-- c --><A><!-- in --><![CDATA[<raw>]]></A>')
    assert root.text == "<raw>"
    # CR LF and lone CR read as LF.
    assert parse(b"<A>a\r\nb\rc</A>").text == "a\nb\nc"


@pytest.mark.parametrize("bad", [b"", b"<A>", b"<A></B>", b"</A>", b"<A/><B/>", b"<A>&bogus;</A>",
                                 b"<A>&amp</A>", b"<A x=1/>", b"text"])
def test_rejects_bad_xml(bad):
    with pytest.raises(xmltree.XMLError):
        parse(bad)


def test_serialize_quotes():
    n = Node("A", [["a", 'say "hi"'], ["b", "it's \"x\""], ["c", "<&>"]])
    out = serialize(n).decode()
    assert out == '<?xml version="1.0" encoding="UTF-8"?>\r\n' \
        "<A a='say \"hi\"' b=\"it's &quot;x&quot;\" c=\"&lt;&amp;&gt;\" />\r\n"


def test_deep_nesting():
    depth = 5000
    data = b"<a>" * depth + b"</a>" * depth
    out = serialize(parse(data))
    assert out.count(b"<a>") == depth - 1 and out.count(b"<a />") == 1  # the innermost is empty
    assert serialize(parse(out)) == out


text = st.text(st.characters(blacklist_categories=("Cs", "Cc")) | st.sampled_from("\n\t"), max_size=20)


@settings(max_examples=200, deadline=None)
@given(st.lists(st.tuples(st.sampled_from(["Name", "Value", "Id"]), text), max_size=3, unique_by=lambda t: t[0]),
       text, text)
def test_serialize_parse_round_trip(attrs, body, tail):
    root = Node("R", [], "", "", [Node("C", [list(a) for a in attrs], body, tail)])
    back = parse(serialize(root))
    c = back.children[0]
    assert c.attrs == [list(a) for a in attrs] and c.text == body and c.tail == tail
