# The engine's card (engine.json): where it listens and its secret, for this
# user only; one engine per user.
import hashlib
import hmac
import os
import stat
import sys

import pytest

from dawcommit.server import enginefile


@pytest.fixture(autouse=True)
def own_config(tmp_path, monkeypatch):
    monkeypatch.setenv("DCM_CONFIG_DIR", str(tmp_path / "config"))


def test_card_written_read_and_removed():
    token = enginefile.new_token()
    assert len(token) >= 40 and token != enginefile.new_token()
    assert enginefile.read() is None
    enginefile.write(51234, token)
    card = enginefile.read()
    assert card["port"] == 51234 and card["token"] == token and card["pid"] == os.getpid()
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(enginefile.path()).st_mode) == 0o600  # this user alone
    enginefile.remove("another engine's token")  # not ours: stays
    assert enginefile.read() is not None
    enginefile.remove(token)
    assert enginefile.read() is None


def test_a_broken_card_is_none():
    os.makedirs(os.path.dirname(enginefile.path()), exist_ok=True)
    for text in ("{", "[]", '{"port": "x", "token": "t"}', '{"port": 1}'):
        with open(enginefile.path(), "w") as f:
            f.write(text)
        assert enginefile.read() is None


def test_proof_is_hmac_sha256():
    want = hmac.new(b"key", b"nonce", hashlib.sha256).hexdigest()
    assert enginefile.proof("key", "nonce") == want
    # RFC 4231 test case 2 (the C++ side checks the same vector).
    assert enginefile.proof("Jefe", "what do ya want for nothing?") == (
        "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843")


def test_one_engine_per_user():
    release = enginefile.hold()
    assert release is not None
    if sys.platform != "win32":  # (flock is per open file on macOS: a second open in this process is refused too)
        assert enginefile.hold() is None
    release()
    again = enginefile.hold()
    assert again is not None
    again()


def test_page_url_keeps_the_token_after_the_hash():
    assert enginefile.page_url(5, "tok") == "http://127.0.0.1:5/#t=tok"
    assert enginefile.page_url(5, "tok", "view=plugin&project=a") == "http://127.0.0.1:5/?view=plugin&project=a#t=tok"
