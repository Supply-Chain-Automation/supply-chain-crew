import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from api import repo, security
from api.config import COOKIE_NAME, COOKIE_SECURE, SESSION_HOURS
from api.deps import current_user
from api.errors import ApiError

router = APIRouter()
_FAILS: dict[str, deque] = defaultdict(lambda: deque(maxlen=10))     # per-email failed logins (in-process throttle)


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/auth/login")
def login(body: LoginIn, response: Response):
    email = body.email.strip().lower()
    now = time.time()
    recent = [t for t in _FAILS[email] if now - t < 300]
    if len(recent) >= 5:
        raise ApiError(429, "TOO_MANY_ATTEMPTS", "Too many failed sign-ins. Wait a few minutes.")
    u = repo.user_for_login(email)
    if not security.verify_password(body.password, u["password_hash"] if u else None) or not u:
        _FAILS[email].append(now)
        raise ApiError(401, "INVALID_CREDENTIALS", "Email or password is wrong.")
    _FAILS.pop(email, None)
    response.set_cookie(COOKIE_NAME, security.make_token(u["id"]), max_age=SESSION_HOURS * 3600, httponly=True,
                        samesite="lax", secure=COOKIE_SECURE, path="/")
    return repo.me(u)


@router.post("/auth/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: dict = Depends(current_user)):
    return repo.me(user)
