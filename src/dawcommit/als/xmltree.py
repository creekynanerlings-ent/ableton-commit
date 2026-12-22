"""A minimal ordered XML tree with byte-exact round-tripping of Ableton Live
Set XML.

The model mirrors ElementTree: character data before the first child is
text, character data after an element is that element's tail.

Ported from R3V internal/xmltree/xmltree.go. Parsing follows Go's
encoding/xml RawToken, not expat: attribute values keep their newlines and
tabs (expat would turn them into spaces), raw CR LF and CR read as LF, and
comments, processing instructions and directives are skipped.
"""

from __future__ import annotations

import re
from typing import Callable, Iterator

XML_DECL = '<?xml version="1.0" encoding="UTF-8"?>\n'


class XMLError(ValueError):
    """The XML can't be parsed (malformed, or an entity this parser doesn't know)."""
    pass


class Node:
    """An XML element that keeps everything needed to write it back byte for byte.

    Attributes:
        tag: The element's name.
        attrs: Its attributes as ``[name, value]`` pairs, in document order.
        text: The text before its first child.
        tail: The text after its end tag, before the next sibling.
        children: Its child elements, in order.
    """
    __slots__ = ("tag", "attrs", "text", "tail", "children")

    def __init__(self, tag: str, attrs: list[list[str]] | None = None, text: str = "", tail: str = "",
                 children: list[Node] | None = None) -> None:
        self.tag = tag
        self.attrs: list[list[str]] = attrs if attrs is not None else []  # [name, value] in order
        self.text = text
        self.tail = tail
        self.children: list[Node] = children if children is not None else []

    def __repr__(self) -> str:
        return f"<Node {self.tag} {len(self.children)} children>"

    # --- attributes ---

    def get(self, name: str) -> str | None:
        """An attribute's value.

        Args:
            name: The attribute's name.

        Returns:
            The value, or None when the element doesn't have it.
        """
        for n, v in self.attrs:
            if n == name:
                return v
        return None

    def attr(self, name: str) -> str:
        """The attribute value, or "" when absent."""
        v = self.get(name)
        return "" if v is None else v

    def has(self, name: str) -> bool:
        """Whether the element has an attribute."""
        return self.get(name) is not None

    def set(self, name: str, value: str) -> None:
        """Sets an attribute, in place when it exists, else added last.

        Args:
            name: The attribute's name.
            value: Its value.
        """
        for a in self.attrs:
            if a[0] == name:
                a[1] = value
                return
        self.attrs.append([name, value])

    def del_attr(self, name: str) -> None:
        """Removes an attribute, when the element has it."""
        for i, a in enumerate(self.attrs):
            if a[0] == name:
                del self.attrs[i]
                return

    # --- navigation ---

    def find(self, path: str) -> Node | None:
        """The first element matching a slash-separated path of child tags
        relative to self, or None."""
        cur = self
        for tag in path.split("/"):
            nxt = cur.child(tag)
            if nxt is None:
                return None
            cur = nxt
        return cur

    def need(self, path: str) -> Node:
        """The element at path (as find), which a Live Set always has: a
        ValueError naming it when it is missing (the set is damaged)."""
        e = self.find(path)
        if e is None:
            raise ValueError(f"<{self.tag}> has no {path}")
        return e

    def find_all(self, path: str) -> list[Node]:
        """All elements matching a slash-separated path relative to self."""
        cur = [self]
        for tag in path.split("/"):
            cur = [cc for c in cur for cc in c.children if cc.tag == tag]
        return cur

    def child(self, tag: str) -> Node | None:
        """The first direct child with the given tag, or None."""
        for c in self.children:
            if c.tag == tag:
                return c
        return None

    def val(self, path: str, default: str = "") -> str:
        """The Value attribute of the element at path, or default."""
        e = self.find(path)
        if e is None:
            return default
        v = e.get("Value")
        return default if v is None else v

    def walk(self, fn: Callable[[Node], bool]) -> None:
        """Visits self and all descendants in document order. Returning False
        from fn skips the node's children."""
        stack = [self]
        while stack:
            n = stack.pop()
            if fn(n):
                stack.extend(reversed(n.children))

    def iter(self, tag: str = "") -> list[Node]:
        """self and all descendants in document order whose tag matches (all
        nodes when tag is "")."""
        return [e for e in self._iter() if not tag or e.tag == tag]

    def _iter(self) -> Iterator[Node]:
        """Yields the element and everything under it, depth first in document order, without recursion."""
        stack = [self]
        while stack:
            n = stack.pop()
            yield n
            stack.extend(reversed(n.children))

    # --- mutation ---

    def clone(self) -> Node:
        """A deep copy of the element and everything under it."""
        return Node(self.tag, [list(a) for a in self.attrs], self.text, self.tail,
                    [c.clone() for c in self.children])

    def index_of(self, child: Node) -> int:
        """A child's position, by identity.

        Args:
            child: The child element.

        Returns:
            Its index, or -1 when it isn't a child.
        """
        for i, c in enumerate(self.children):
            if c is child:
                return i
        return -1

    def insert(self, i: int, child: Node) -> None:
        """Inserts a child.

        Args:
            i: Where (as for ``list.insert``).
            child: The element to insert.
        """
        self.children.insert(i, child)

    def append(self, child: Node) -> None:
        """Adds a child after the others."""
        self.children.append(child)

    def remove(self, child: Node) -> bool:
        """Removes a child, by identity.

        Args:
            child: The child element.

        Returns:
            False when it wasn't a child.
        """
        i = self.index_of(child)
        if i < 0:
            return False
        del self.children[i]
        return True

    def replace(self, old: Node, new: Node) -> bool:
        """Swaps old for new at the same position, keeping old's tail."""
        i = self.index_of(old)
        if i < 0:
            return False
        new.tail = old.tail
        self.children[i] = new
        return True


# --- parsing (Go's RawToken) ---

_NAME = r"[^\s<>/=\"'!?]+"
_TOKEN = re.compile(
    r"(?P<text>[^<]+)"
    r"|<!--(?P<comment>.*?)-->"
    r"|<!\[CDATA\[(?P<cdata>.*?)\]\]>"
    r"|<\?(?P<pi>.*?)\?>"
    r"|<!(?P<directive>[^>]*)>"
    rf"|</(?P<end>{_NAME})\s*>"
    rf"|<(?P<start>{_NAME})(?P<attrs>(?:\s+{_NAME}\s*=\s*(?:\"[^\"]*\"|'[^']*'))*)\s*(?P<close>/?)>",
    re.S,
)
_ATTR = re.compile(rf"({_NAME})\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
_ENTITY = re.compile(r"&(#x[0-9a-fA-F]+|#[0-9]+|[A-Za-z][A-Za-z0-9]*);")
_ENTITIES = {"amp": "&", "lt": "<", "gt": ">", "apos": "'", "quot": '"'}


def _entity(m: re.Match) -> str:
    """The text an entity reference stands for (``&amp;``, ``&#10;``, ``&#x3c;``).

    Args:
        m: The match of the reference; group 1 is its name.

    Returns:
        The character(s).

    Raises:
        XMLError: The reference is invalid or unknown.
    """
    e = m.group(1)
    if e[0] == "#":
        try:
            return chr(int(e[2:], 16) if e[1] in "xX" else int(e[1:]))  # &#x3c; (hex) or &#60; (decimal)
        except (ValueError, OverflowError):
            raise XMLError(f"xmltree: invalid character entity &{e};") from None
    if e in _ENTITIES:
        return _ENTITIES[e]
    raise XMLError(f"xmltree: invalid character entity &{e};")


def _text(raw: str) -> str:
    """Character data as Go's decoder gives it: raw CR LF and CR as LF,
    entities decoded."""
    if "\r" in raw:
        raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    if "&" in raw:
        if _ENTITY.sub("", raw).count("&"):
            raise XMLError("xmltree: invalid character entity (no semicolon)")
        raw = _ENTITY.sub(_entity, raw)
    return raw


def parse(data: bytes | str) -> Node:
    """Reads an XML document and returns its root element."""
    s = data.decode("utf-8") if isinstance(data, (bytes, bytearray, memoryview)) else data
    if s.startswith("\ufeff"):  # a byte order mark
        s = s[1:]
    stack: list[Node] = []  # the elements open at this point, innermost last
    root: Node | None = None
    pos = 0
    # The document is read as one token after another (a tag, text, a comment, ...):
    # a gap between tokens is text no token matches, so a syntax error.
    for m in _TOKEN.finditer(s):
        if m.start() != pos:
            raise XMLError(f"xmltree: syntax error at offset {pos}")
        pos = m.end()
        kind = m.lastgroup
        # a start tag: lastgroup is the last of its groups that matched
        if kind == "start" or kind == "attrs" or kind == "close":
            n = Node(m.group("start"))
            attrs = m.group("attrs")
            if attrs:
                for a in _ATTR.finditer(attrs):
                    v = a.group(2) if a.group(2) is not None else a.group(3)  # double- or single-quoted
                    n.attrs.append([a.group(1), _text(v)])
            if not stack:
                if root is not None:
                    raise XMLError("xmltree: multiple root elements")
                root = n
            else:
                stack[-1].children.append(n)
            if not m.group("close"):  # <tag/> closes itself
                stack.append(n)
        elif kind == "end":
            if not stack:
                raise XMLError(f"xmltree: unexpected </{m.group('end')}>")
            if stack[-1].tag != m.group("end"):
                raise XMLError(f"xmltree: element <{stack[-1].tag}> closed by </{m.group('end')}>")
            stack.pop()
        elif kind in ("text", "cdata"):
            if not stack:
                continue  # whitespace outside the root element
            t = _text(m.group("text")) if kind == "text" else m.group("cdata").replace("\r\n", "\n").replace("\r", "\n")
            t = t.replace("\r\n", "\n")
            # Text before an element's first child is its text; after a child, that child's tail.
            p = stack[-1]
            if not p.children:
                p.text += t
            else:
                p.children[-1].tail += t
        # comments, processing instructions and directives: skipped
    if pos != len(s):
        raise XMLError(f"xmltree: syntax error at offset {pos}")
    if stack:
        raise XMLError(f"xmltree: unexpected EOF: <{stack[-1].tag}> not closed")
    if root is None:
        raise XMLError("xmltree: no root element")
    return root


# --- writing (as Live does) ---

_TEXT_ESC = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;"})


def _attr_value(v: str) -> str:
    """An attribute value escaped and quoted as Live writes it (single quotes when it has only double quotes)."""
    v = v.translate(_TEXT_ESC)
    if '"' in v and "'" not in v:
        return "'" + v + "'"
    return '"' + v.replace('"', "&quot;") + '"'


def serialize(root: Node) -> bytes:
    """The document the way Live writes it: XML declaration, CRLF line
    endings, single-quoted attributes when the value contains a double
    quote."""
    out: list[str] = [XML_DECL]
    _write(out, root)
    out.append("\n")
    return "".join(out).replace("\n", "\r\n").encode("utf-8")


def _write(out: list[str], root: Node) -> None:
    """Writes an element and everything under it as XML.

    Args:
        out: Where the pieces of text go.
        root: The element.
    """
    # Iterative: Live sets nest deep enough to matter for recursion.
    stack: list[tuple[Node, bool]] = [(root, False)]  # (element, True) once its children are written: its end tag is next
    while stack:
        n, closing = stack.pop()
        if closing:
            out.append("</" + n.tag + ">" + n.tail.translate(_TEXT_ESC))
            continue
        out.append("<" + n.tag)
        for name, value in n.attrs:
            out.append(" " + name + "=" + _attr_value(value))
        if not n.children and n.text == "":  # empty: <Tag ... />, as Live writes it
            out.append(" />" + n.tail.translate(_TEXT_ESC))
            continue
        out.append(">" + n.text.translate(_TEXT_ESC))
        stack.append((n, True))
        for c in reversed(n.children):  # reversed, so the first child is popped first
            stack.append((c, False))
