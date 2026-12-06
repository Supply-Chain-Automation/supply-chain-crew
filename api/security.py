"""Password hashing (stdlib pbkdf2) and signed session tokens (stdlib HMAC). No secrets are logged."""
import base64
import hashlib
import hmac
import json
import time

from api.config import SESSION_HOURS, session_secret

_DUMMY = "pbkdf2_sha256$120000$00000000000000000000000000000000$" + "0" * 64


def hash_password(password: str, salt_hex: str, iterations: int = 120_000) -> str:
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt_hex}${h}"


def verify_password(password: str, stored: str | None) -> bool:
    """Constant-time check. A missing user is checked against a dummy hash so timing does not reveal who exists."""
    ok_format = bool(stored) and stored.count("$") == 3 and stored.startswith("pbkdf2_sha256$")
    algo, it, salt, digest = (stored if ok_format else _DUMMY).split("$")
    try:
        got = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(it)).hex()
    except ValueError:
        return False
    return hmac.compare_digest(got, digest) and ok_format


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sig(msg: str) -> str:
    return _b64(hmac.new(session_secret(), msg.encode(), hashlib.sha256).digest())


def make_token(user_id: int, now: float | None = None, hours: int = SESSION_HOURS) -> str:
    payload = _b64(json.dumps({"uid": user_id, "exp": int((now or time.time()) + hours * 3600)}, separators=(",", ":")).encode())
    return f"{payload}.{_sig(payload)}"


def read_token(token: str | None, now: float | None = None) -> int | None:
    """User id from a valid, unexpired token; None otherwise."""
    if not token or token.count(".") != 1:
        return None
    payload, sig = token.split(".")
    if not hmac.compare_digest(sig, _sig(payload)):
        return None
    try:
        data = json.loads(_unb64(payload))
        if int(data["exp"]) < (now or time.time()):
            return None
        return int(data["uid"])
    except (ValueError, KeyError, TypeError):
        return None
