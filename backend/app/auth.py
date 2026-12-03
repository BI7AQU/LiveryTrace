"""Single-user authentication.

The app is meant to live on a home server / NAS, so the requirement is modest:
one account (default ``admin/admin``), changeable from the settings page, and a
signed cookie so the browser stays logged in. Passwords are stored as
PBKDF2-SHA256 with a per-user salt; sessions are HMAC-signed tokens carrying the
user's ``updated`` timestamp, which means changing the password immediately
invalidates every existing cookie.

Set ``LT_AUTH=off`` to disable the guard (local development / reverse-proxy auth).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from typing import Any

from . import config, db

COOKIE_NAME = "lt_session"
ITERATIONS = 210_000
DEFAULT_USER = "admin"
DEFAULT_PASSWORD = "admin"
_OFF = {"off", "0", "false", "no", "disabled"}

_attempts: dict[str, list[float]] = {}
_attempt_lock = threading.Lock()


class AuthError(Exception):
    def __init__(self, message: str, status: int = 401):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- passwords
def hash_password(password: str, salt: str | None = None,
                  iterations: int = ITERATIONS) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                 bytes.fromhex(salt), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt, digest = (stored or "").split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations)
        ).hex()
        return hmac.compare_digest(candidate, digest)
    except (ValueError, TypeError):
        return False


def ensure_default_user() -> bool:
    """Create admin/admin on first boot, and never allow zero admins.

    Older builds could demote every account (changing your own password reset
    the role to viewer). If that happened, promote the oldest account back so
    user management is reachable again.
    """
    if not db.user_count():
        db.user_set(DEFAULT_USER, hash_password(DEFAULT_PASSWORD), role="admin")
        return True
    if db.user_admins() == 0:
        first = db.conn().execute(
            "SELECT username FROM users ORDER BY rowid LIMIT 1"
        ).fetchone()
        if first:
            db.user_update(first["username"], role="admin")
            return True
    return False


def is_default_password(username: str = DEFAULT_USER) -> bool:
    user = db.user_get(username)
    return bool(user) and verify_password(DEFAULT_PASSWORD, user["password"])


# ---------------------------------------------------------------- config
def enabled() -> bool:
    return (os.environ.get("LT_AUTH", "") or "").strip().lower() not in _OFF


def _secret() -> bytes:
    cfg = config.load()
    secret = (cfg.get("auth") or {}).get("secret") or ""
    if not secret:
        secret = secrets.token_urlsafe(32)
        config.save({"auth": {"secret": secret}})
    return secret.encode("utf-8")


def session_seconds() -> int:
    days = int((config.load().get("auth") or {}).get("session_days") or 7)
    return max(1, min(days, 90)) * 86400


# ---------------------------------------------------------------- tokens
def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue_token(username: str) -> str:
    user = db.user_get(username)
    if not user:
        raise AuthError("账号不存在", 401)
    payload = {
        "u": username,
        "v": float(user["updated"]),
        "exp": int(time.time()) + session_seconds(),
        "n": secrets.token_hex(6),
    }
    body = _b64(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64(hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify_token(token: str) -> dict[str, Any] | None:
    try:
        body, sig = (token or "").split(".", 1)
        expected = _b64(hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(_unb64(body))
        if int(payload.get("exp") or 0) < time.time():
            return None
        user = db.user_get(payload.get("u") or "")
        if not user or float(user["updated"]) != float(payload.get("v") or -1):
            return None
        return {
            "username": user["username"],
            "role": user.get("role") or "viewer",
            "exp": payload["exp"],
        }
    except (ValueError, KeyError, TypeError):
        return None


def token_from_request(request) -> str:
    header = request.headers.get("authorization") or ""
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.cookies.get(COOKIE_NAME) or ""


def current_user(request) -> dict[str, Any] | None:
    return verify_token(token_from_request(request))


# ---------------------------------------------------------------- login
def _client_key(request) -> str:
    return request.client.host if request.client else "unknown"


def _check_rate(request) -> None:
    now = time.time()
    key = _client_key(request)
    with _attempt_lock:
        hits = [t for t in _attempts.get(key, []) if now - t < 300]
        if len(hits) >= 10:
            raise AuthError("尝试过于频繁，请 5 分钟后再试", 429)
        hits.append(now)
        _attempts[key] = hits


def login(username: str, password: str, request=None) -> str:
    if request is not None:
        _check_rate(request)
    username = (username or "").strip()
    user = db.user_get(username)
    if not user or not verify_password(password or "", user["password"]):
        raise AuthError("用户名或密码错误", 401)
    db.user_touch(username)
    return issue_token(username)


def is_admin(user: dict[str, Any] | None) -> bool:
    return bool(user) and (user.get("role") or "") == "admin"


def require_admin(user: dict[str, Any] | None) -> None:
    if not is_admin(user):
        raise AuthError("只有管理员可以执行该操作", 403)


def change_credentials(current_password: str, new_username: str,
                       new_password: str, actor: str = "") -> tuple[str, str]:
    """Rename/rotate one account. Returns (fresh token, username)."""
    ensure_default_user()
    username = (actor or "").strip()
    row = db.user_get(username) if username else None
    if not row:
        first = db.conn().execute("SELECT * FROM users ORDER BY rowid LIMIT 1").fetchone()
        row = dict(first) if first else None
    if not row:
        raise AuthError("账号不存在", 401)
    current = dict(row)
    if not verify_password(current_password or "", current["password"]):
        raise AuthError("当前密码不正确", 400)

    new_username = (new_username or current["username"]).strip() or current["username"]
    password_hash = hash_password(new_password) if new_password else current["password"]
    if new_username != current["username"]:
        if db.user_get(new_username):
            raise AuthError("用户名已被占用", 400)
        db.user_rename(current["username"], new_username, password_hash)
    else:
        db.user_set(new_username, password_hash, role=current.get("role") or "admin")
    return issue_token(new_username), new_username


def create_user(username: str, password: str, role: str = "viewer") -> dict[str, Any]:
    username = (username or "").strip()
    if len(username) < 2 or len(username) > 32:
        raise AuthError("用户名需 2–32 个字符", 400)
    if not re.fullmatch(r"[A-Za-z0-9_.\-@]+", username):
        raise AuthError("用户名只能包含字母、数字、下划线、点、横线或 @", 400)
    if len(password or "") < 4:
        raise AuthError("密码至少 4 位", 400)
    if role not in ("admin", "viewer"):
        raise AuthError("角色只能是 admin 或 viewer", 400)
    if db.user_get(username):
        raise AuthError("用户名已存在", 400)
    db.user_set(username, hash_password(password), role=role)
    return {"username": username, "role": role}


def public_user(request) -> dict[str, Any] | None:
    if not enabled():
        return {"username": "admin", "role": "admin", "auth_disabled": True,
                "default_password": False}
    user = current_user(request)
    if not user:
        return None
    return {
        "username": user["username"],
        "role": user["role"],
        "auth_disabled": False,
        "default_password": is_default_password(user["username"]),
    }
