from fastapi import Depends, Request

from api import repo, security
from api.config import COOKIE_NAME
from api.errors import ApiError


def current_user(request: Request) -> dict:
    uid = security.read_token(request.cookies.get(COOKIE_NAME))
    user = repo.user_by_id(uid) if uid else None
    if not user:
        raise ApiError(401, "UNAUTHENTICATED", "Sign in first.")
    return user


def require(*roles: str):
    allowed = set(roles)

    def dep(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in allowed:
            raise ApiError(403, "FORBIDDEN", f"Your role ({user['role']}) cannot do this.")
        return user
    return dep
