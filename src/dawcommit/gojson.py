"""JSON exactly as Go's encoding/json writes it.

Version ids are the SHA-256 of a record's encoding, so a record must come out
byte for byte as R3V's Go code writes it: json.MarshalIndent with HTML
escaping (<, >, & as \\u003c, \\u003e, \\u0026), U+2028/U+2029 escaped, \\b and \\f
short, other control characters as \\u00xx, everything else as UTF-8.

Values are Python dicts (in field order), lists, str, int, float, bool and
None (null). Go's omitempty is the caller's to apply: leave the key out.
"""

from __future__ import annotations

from .goconv import json_float

_SHORT = {'"': '\\"', "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t", "\b": "\\b", "\f": "\\f"}
_HTML = {"<": "\\u003c", ">": "\\u003e", "&": "\\u0026", "\u2028": "\\u2028", "\u2029": "\\u2029"}


def _escape_char(c: str) -> str:
    """A character in a JSON string as Go writes it (HTML characters and controls escaped)."""
    if c in _SHORT:
        return _SHORT[c]
    if c in _HTML:
        return _HTML[c]
    if c < " ":
        return "\\u00%02x" % ord(c)
    return c


_TABLE = {i: _escape_char(chr(i)) for i in range(0x80)}
_TABLE[0x2028] = "\\u2028"
_TABLE[0x2029] = "\\u2029"


def quote(s: str) -> str:
    """A string as Go writes it, quotes included."""
    return '"' + s.translate(_TABLE) + '"'


def _encode(v, indent: str, level: int, out: list[str]) -> None:
    """Writes a value as Go's ``json.MarshalIndent`` does.

    Args:
        v: The value (dict, list, str, int, float, bool or None).
        indent: One level's indent.
        level: How deep the value is.
        out: Where the pieces of text go.
    """
    if v is None:
        out.append("null")
    # True and False before int: Python's bools are ints too.
    elif v is True:
        out.append("true")
    elif v is False:
        out.append("false")
    elif isinstance(v, int):
        out.append(str(v))
    elif isinstance(v, float):
        out.append(json_float(v))
    elif isinstance(v, str):
        out.append(quote(v))
    elif isinstance(v, (list, tuple)):
        if not v:
            out.append("[]")  # Go writes an empty list on one line
            return
        inner = "\n" + indent * (level + 1)
        out.append("[")
        for i, item in enumerate(v):
            out.append(("," if i else "") + inner)
            _encode(item, indent, level + 1, out)
        out.append("\n" + indent * level + "]")
    elif isinstance(v, dict):
        if not v:
            out.append("{}")
            return
        inner = "\n" + indent * (level + 1)
        out.append("{")
        for i, (k, item) in enumerate(v.items()):
            out.append(("," if i else "") + inner + quote(k) + ": ")  # keys in the dict's order: the caller gives Go's field order
            _encode(item, indent, level + 1, out)
        out.append("\n" + indent * level + "}")
    else:
        raise TypeError(f"gojson: can't encode {type(v).__name__}")


def marshal_indent(v, indent: str = "  ") -> str:
    """json.MarshalIndent(v, "", indent)."""
    out: list[str] = []
    _encode(v, indent, 0, out)
    return "".join(out)


def marshal(v) -> str:
    """json.Marshal(v): compact, no spaces."""
    return _compact(v)


def _compact(v) -> str:
    """A value as Go's ``json.Marshal`` writes it: compact, no spaces."""
    if isinstance(v, dict):
        return "{" + ",".join(quote(k) + ":" + _compact(x) for k, x in v.items()) + "}"
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(_compact(x) for x in v) + "]"
    return marshal_indent(v)
