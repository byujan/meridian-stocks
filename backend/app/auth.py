"""Local username/password accounts with server-side sessions.

Passwords are hashed with scrypt (standard library). The browser holds a random session token in an
HttpOnly cookie; the database stores only its SHA-256, so a copied database can't be used to sign in.
"""
import hashlib
import hmac
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response

from . import store
from .config import get_settings

COOKIE = "meridian_session"
_N, _R, _P = 2**14, 8, 1
MAX_FAILS, LOCK_SECONDS = 5, 60
_fails: dict[str, tuple[int, float]] = {}  # username -> (failures, locked_until)
_lock = threading.Lock()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got.hex(), digest)


# A real hash to check against when the username doesn't exist, so timing doesn't reveal which usernames exist.
_DUMMY_HASH = hash_password(secrets.token_hex(8))


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def check_lock(username: str) -> None:
    key = username.lower()
    with _lock:
        fails, until = _fails.get(key, (0, 0.0))
    if until > time.monotonic():
        raise HTTPException(429, f"Too many attempts. Try again in {int(until - time.monotonic()) + 1} seconds.")


def record_failure(username: str) -> None:
    key = username.lower()
    with _lock:
        fails, _ = _fails.get(key, (0, 0.0))
        fails += 1
        _fails[key] = (0, time.monotonic() + LOCK_SECONDS) if fails >= MAX_FAILS else (fails, 0.0)


def clear_failures(username: str) -> None:
    with _lock:
        _fails.pop(username.lower(), None)


def authenticate(username: str, password: str) -> dict:
    check_lock(username)
    user = store.get_user_by_name(username)
    if not verify_password(password, user["password_hash"] if user else _DUMMY_HASH) or user is None:
        record_failure(username)
        raise HTTPException(401, "Incorrect username or password.")
    clear_failures(username)
    return {"id": user["id"], "username": user["username"], "created_at": user["created_at"]}


def start_session(response: Response, user_id: str) -> None:
    s = get_settings()
    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(days=s.session_days)
    store.create_session(_token_hash(token), user_id, expires.isoformat(timespec="seconds"))
    response.set_cookie(COOKIE, token, max_age=s.session_days * 86400, httponly=True, samesite="lax",
                        secure=s.cookie_secure, path="/")


def end_session(request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        store.delete_session(_token_hash(token))
    response.delete_cookie(COOKIE, path="/")


def current_user(request: Request) -> dict:
    """FastAPI dependency: the signed-in user, or 401."""
    token = request.cookies.get(COOKIE)
    user = store.get_session_user(_token_hash(token)) if token else None
    if user is None:
        raise HTTPException(401, "Please sign in.")
    return user
