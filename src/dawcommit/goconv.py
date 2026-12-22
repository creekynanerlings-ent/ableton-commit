"""Go's conversions where Python's differ, so ported code gives the same
results: strconv.ParseFloat/Atoi (stricter than float()/int()),
math.Round (half away from zero, not half to even), strings.TrimSpace
(unicode.IsSpace, not str.isspace), and encoding/json's float64.
"""

from __future__ import annotations

import math
import re

_FLOAT = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_SPECIAL = re.compile(r"[+-]?(?:inf|infinity|nan)", re.I)
_INT = re.compile(r"[+-]?\d+")


def parse_float(s: str) -> tuple[float, bool]:
    """strconv.ParseFloat(s, 64): the value and whether it parsed. Out of
    range gives ±Inf and False, as Go's ErrRange does."""
    if _FLOAT.fullmatch(s):
        v = float(s)
        return v, not math.isinf(v)
    if _SPECIAL.fullmatch(s):
        return float(s), True
    return 0.0, False


def atoi(s: str) -> tuple[int, bool]:
    """strconv.Atoi(s): the value (0 when it fails) and whether it parsed."""
    if not _INT.fullmatch(s):
        return 0, False
    v = int(s)
    if not -(1 << 63) <= v < 1 << 63:  # an int64, as Go's int is on 64-bit systems
        return 0, False
    return v, True


def round_go(x: float) -> float:
    """math.Round: half away from zero."""
    if math.isnan(x) or math.isinf(x):
        return x
    a = abs(x)
    r = math.floor(a)
    # (a - floor(a) is exact; floor(a + 0.5) is not: it rounds the float just
    # below 0.5 up to 1)
    if a - r >= 0.5:
        r += 1
    return math.copysign(r, x)


# unicode.IsSpace: these, plus the Unicode White_Space property (Z*).
_GO_SPACE = "\t\n\v\f\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"


def trim_space(s: str) -> str:
    """strings.TrimSpace."""
    return s.strip(_GO_SPACE)


def _positional(r: str) -> str:
    """A number's repr in positional notation (no exponent), without trailing zeros."""
    from decimal import Decimal

    s = format(Decimal(r), "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def json_float(f: float) -> str:
    """encoding/json's float64: 'f' format unless the exponent is < -6 or
    >= 21, shortest digits, e-07 written e-7."""
    if math.isnan(f) or math.isinf(f):
        raise ValueError(f"json: unsupported value: {f}")
    a = abs(f)
    if a != 0 and (a < 1e-6 or a >= 1e21):
        # (repr writes these with an exponent: it does from 1e16, and below 1e-4)
        m, _, x = repr(f).partition("e")
        sign, digits = x[0], x[1:].lstrip("0") or "0"
        return f"{m}e{sign}{digits}"
    if f == 0:
        return "-0" if math.copysign(1, f) < 0 else "0"
    return _positional(repr(f))  # repr has the shortest digits that read back the same, as Go
