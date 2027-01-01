"""Cookie session auth. Only active when APP_ACCESS_PASSWORD is set.

Session cookie value: base64url(expiry_epoch + "." + HMAC_SHA256(secret, expiry)).
No server-side session store needed; the secret never leaves the server.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

from fastapi import Request

from app import config


def _secret() -> bytes:
    # SESSION_SECRET if provided, else derive from the access password itself.
    raw = config.SESSION_SECRET or config.APP_ACCESS_PASSWORD
    return hashlib.sha256(raw.encode()).digest()


def create_session_token() -> str:
    expiry = int(time.time()) + config.SESSION_TTL_SECONDS
    msg = str(expiry).encode()
    sig = hmac.new(_secret(), msg, hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{expiry}.{sig}".encode()).decode()


def verify_session_token(token: str) -> bool:
    try:
        raw = base64.urlsafe_b64decode(token.encode()).decode()
        expiry_s, sig = raw.split(".", 1)
        if int(expiry_s) < int(time.time()):
            return False
        expected = hmac.new(_secret(), expiry_s.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, sig)
    except Exception:
        return False


def check_password(password: str) -> bool:
    if not config.APP_ACCESS_PASSWORD:
        return False
    return secrets.compare_digest(password, config.APP_ACCESS_PASSWORD)


def is_authenticated(request: Request) -> bool:
    if not config.auth_enabled():
        return True
    token = request.cookies.get(config.SESSION_COOKIE_NAME)
    return bool(token) and verify_session_token(token)
