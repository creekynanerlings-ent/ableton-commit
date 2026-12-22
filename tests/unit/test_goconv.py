# Go's conversions, as ported code needs them: the values Go itself gives.
import math

import pytest

from abletoncommit.goconv import atoi, json_float, parse_float, round_go, trim_space


@pytest.mark.parametrize("s, want, ok", [
    ("1.5", 1.5, True), ("-.5", -0.5, True), ("3.", 3.0, True), ("1e3", 1000.0, True), ("+2E-2", 0.02, True),
    ("1e400", math.inf, False), ("-1e400", -math.inf, False),  # out of range: ±Inf and ErrRange
    ("inf", math.inf, True), ("-Infinity", -math.inf, True),
    (" 1", 0.0, False), ("1 ", 0.0, False), ("", 0.0, False), ("1,5", 0.0, False), ("abc", 0.0, False),
])
def test_parse_float_as_strconv(s, want, ok):
    assert parse_float(s) == (want, ok)


def test_parse_float_nan():
    v, ok = parse_float("NaN")
    assert math.isnan(v) and ok


@pytest.mark.parametrize("s, want", [
    ("12", (12, True)), ("+5", (5, True)), ("-0", (0, True)),
    ("9223372036854775807", (9223372036854775807, True)), ("-9223372036854775808", (-(1 << 63), True)),
    ("9223372036854775808", (0, False)),  # (ErrRange)
    ("1.0", (0, False)), (" 1", (0, False)), ("", (0, False)), ("0x10", (0, False)),
])
def test_atoi_as_strconv(s, want):
    assert atoi(s) == want


@pytest.mark.parametrize("x, want", [
    (0.5, 1.0), (-0.5, -1.0), (2.5, 3.0), (-2.5, -3.0), (1.4, 1.0),
    (0.49999999999999994, 0.0),  # (the float just below 0.5: floor(x + 0.5) would say 1)
    (math.inf, math.inf), (-math.inf, -math.inf),
])
def test_round_half_away_from_zero(x, want):
    assert round_go(x) == want


def test_round_keeps_nan_and_the_sign_of_zero():
    assert math.isnan(round_go(math.nan))
    assert math.copysign(1, round_go(-0.2)) == -1  # (math.Round(-0.2) is -0)


def test_trim_space_as_unicode_isspace():
    assert trim_space("　\t x y \x85 ") == "x y"
    assert trim_space("​x") == "​x"  # (a zero-width space isn't space to Go)


@pytest.mark.parametrize("f, want", [
    (0.0, "0"), (1.0, "1"), (-2.5, "-2.5"), (100.0, "100"), (0.1, "0.1"), (1e20, "100000000000000000000"),
    (1e21, "1e+21"), (1.5e300, "1.5e+300"), (0.000001, "0.000001"), (1e-7, "1e-7"), (-5e-7, "-5e-7"),
    (1.23456789e23, "1.23456789e+23"),
])
def test_json_float_as_encoding_json(f, want):
    assert json_float(f) == want


@pytest.mark.parametrize("f", [math.nan, math.inf, -math.inf])
def test_json_float_refuses_what_json_cant_hold(f):
    with pytest.raises(ValueError):
        json_float(f)
