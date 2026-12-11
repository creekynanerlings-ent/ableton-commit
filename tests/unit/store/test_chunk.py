# Ported from R3V internal/chunk/chunk_test.go. R3V's own golden pieces cut
# Go math/rand data; here the golden file has pieces Go cut from data both
# languages can make (conftest.stream).
import io
import os

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from abletoncommit.store import chunk
from abletoncommit.store._gear import GEAR
from abletoncommit.store.chunk import AVG, MAX, MIN

from ...conftest import stream


def pieces(b: bytes) -> list[chunk.Piece]:
    out, joined = [], bytearray()

    def add(p):
        joined.extend(p)
        out.append(chunk.Piece(chunk.hash_of(p), len(p)))

    chunk.cut_stream(io.BytesIO(b), add)
    assert bytes(joined) == b, "pieces don't join into the file"
    return out


def test_gear_is_gos(formats):
    assert [str(g) for g in GEAR] == formats["gear"]


def test_fixed_boundaries(formats):
    """The cutting is part of the format: Go's pieces, exactly."""
    for case in formats["chunks"]:
        kind, n = case["data"], case["size"]
        data = bytes(n) if kind == "zeros" else stream(kind.split(":", 1)[1], n)
        ps = pieces(data)
        assert [p.size for p in ps] == case["sizes"], f"{kind} {n}"
        assert [p.hash for p in ps] == case["hashes"], f"{kind} {n}"


def test_sizes():
    zeros = bytes(10 << 20)  # no cut point: MAX each
    for i, p in enumerate(pieces(zeros)[:2]):
        assert p.size == MAX, f"zeros: piece {i}"
    ps = pieces(stream("sizes", 64 << 20))
    for i, p in enumerate(ps):
        assert p.size <= MAX and (p.size >= MIN or i == len(ps) - 1), f"piece {i}: {p.size}"
    avg = sum(p.size for p in ps) // len(ps)
    assert AVG // 2 <= avg <= AVG * 2, f"average piece {avg}"
    for n in (0, 1, MIN, MAX, MAX + 1):
        pieces(stream("edge", n))


def test_edit_keeps_most_pieces():
    """An edit in the middle changes the pieces around it only."""
    old = stream("edit", 40 << 20)
    edited = old[: 17 << 20] + b"a new actor in the level" + old[17 << 20 :]
    have = {p.hash for p in pieces(old)}
    fresh = sum(p.size for p in pieces(edited) if p.hash not in have)
    assert fresh <= 2 * MAX, f"{fresh} bytes new after a small insert"


def test_list_file(tmp_path):
    b = stream("list", 18 << 20)
    p = tmp_path / "level.umap"
    p.write_bytes(b)
    lst, whole = chunk.list_file(str(p))
    assert whole == chunk.hash_of(b) and lst.size() == len(b)
    back = chunk.parse(lst.encode())
    assert len(back.pieces) == len(lst.pieces) and back.pieces[3] == lst.pieces[3]
    for bad in (b"", b"hello\n", b"r3v-chunks 1 x\nabc 12\n", b"r3v-chunks 2 x\n"):
        with pytest.raises(ValueError):
            chunk.parse(bad)


def test_parse_rejects_bad_sizes():
    h = "a" * 64
    for bad in (f"0", f"-1", f"{(1 << 30) + 1}", "x"):
        with pytest.raises(ValueError):
            chunk.parse(f"r3v-chunks 1 fastcdc-gear\n{h} {bad}\n".encode())


def test_hashes_once():
    a, b = chunk.Piece("a" * 64, 1), chunk.Piece("b" * 64, 2)
    assert chunk.List([a, b, a]).hashes() == ["a" * 64, "b" * 64]


def test_encode_header():
    assert chunk.List().encode() == f"r3v-chunks 1 fastcdc-gear {MIN} {AVG} {MAX}\n".encode()


def _with_cut_near(seed: int, at: int, n: int) -> bytes:
    """Random bytes, of n, so a scalar check stays quick: zeros up to at hash
    to a constant, so the cut usually comes soon after."""
    rnd = stream(str(seed), n - at)
    return bytes(at) + rnd


@settings(max_examples=25, deadline=None)
@given(seed=st.integers(0, 10**6), at=st.sampled_from([MIN - 5, MIN + 3, AVG - 40, AVG + 7]),
       extra=st.integers(0, 64 << 10))
def test_vectorized_cut_matches_go_loop(seed, at, extra):
    """cut() (numpy) finds the same point as Go's loop, across the AVG mask
    switch and at window edges."""
    b = _with_cut_near(seed, at, min(at + extra + 300_000, MAX + 10))
    assert chunk.cut(b) == chunk._cut_scalar(b)


@pytest.mark.slow
def test_vectorized_cut_matches_go_loop_random():
    for seed in range(3):
        b = stream(f"scalar{seed}", MAX)
        assert chunk.cut(b) == chunk._cut_scalar(b)


@settings(max_examples=30, deadline=None)
@given(st.binary(max_size=1 << 16), st.integers(0, 3))
def test_pieces_join(b, reps):
    pieces(b * (reps + 1))
