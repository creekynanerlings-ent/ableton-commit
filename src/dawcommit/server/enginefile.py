"""The running engine's card: where it listens and its secret, so the plug-in
(and ``dcm serve`` started again) can find it.

Anything on this computer can connect to 127.0.0.1, other user accounts and
sandboxed apps included, so the engine answers its API only to requests
that carry its token. The token is in ``engine.json`` in the user's own
settings folder (registry.config_dir), readable by the user alone.

A caller proves it found the real engine with ``GET /api/hello?nonce=...``:
the engine answers proof(token, nonce), which only the holder of the token
can work out. The plug-in checks that before it hands the token to a page,
so a program that took the port can't pretend to be the engine.

One engine per user: it holds ``engine.lock`` while it runs.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from collections.abc import Callable

from .. import __version__
from ..platform import flock
from ..store.store import write_atomic
from .registry import config_dir

FILE = "engine.json"
LOCK = "engine.lock"
HEADER = "X-DCM-Token"


def path() -> str:
    """Where the card is."""
    return os.path.join(config_dir(), FILE)


def new_token() -> str:
    """A fresh secret: 32 random bytes, URL-safe base64 (43 characters)."""
    return secrets.token_urlsafe(32)


def proof(token: str, nonce: str) -> str:
    """What the engine answers to a nonce: HMAC-SHA256(token, nonce), as hex.

    Args:
        token: The engine's secret.
        nonce: The caller's random challenge.

    Returns:
        64 hex digits.
    """
    return hmac.new(token.encode(), nonce.encode(), hashlib.sha256).hexdigest()


def same(a: str, b: str) -> bool:
    """Whether two secrets are equal, in a time that doesn't tell where they differ."""
    return hmac.compare_digest(a.encode(), b.encode())


def hold() -> Callable[[], None] | None:
    """Takes the one-engine-per-user lock.

    Returns:
        The function that lets it go, or None when another engine holds it.
    """
    try:
        return flock.lock(os.path.join(config_dir(), LOCK))
    except flock.BusyError:
        return None


def write(port: int, token: str) -> None:
    """Writes the card for an engine listening on port, readable by this user alone.

    Args:
        port: The port it listens on.
        token: Its secret.
    """
    data = {"port": port, "pid": os.getpid(), "token": token, "version": __version__}
    write_atomic(path(), (json.dumps(data, indent=2) + "\n").encode())
    try:
        os.chmod(path(), 0o600)
    except OSError:  # pragma: no cover - (Windows: the folder's own permissions apply)
        pass


def read() -> dict | None:
    """The card of the engine that runs, or None when there is none (or it can't be read)."""
    try:
        with open(path(), "rb") as f:
            data = json.loads(f.read())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("port"), int) or not isinstance(data.get("token"), str):
        return None
    return data


def remove(token: str) -> None:
    """Takes the card away, if it's still this engine's (named by its token).

    Args:
        token: The engine's secret.
    """
    card = read()
    if card is not None and same(card["token"], token):
        try:
            os.remove(path())
        except OSError:
            pass


def page_url(port: int, token: str, query: str = "") -> str:
    """The app's page on the engine, with the token after ``#`` (a browser
    never sends that part to a server, so it stays out of logs).

    Args:
        port: The engine's port.
        token: Its secret.
        query: A query string for the page, without ``?`` ("" for none).

    Returns:
        The URL.
    """
    return f"http://127.0.0.1:{port}/" + (f"?{query}" if query else "") + f"#t={token}"
