"""Authentication and authorization dependencies for protected endpoints."""

from __future__ import annotations

from fastapi import Request

from app.errors import AppError
from app.services.auth import AuthenticatedUser


def require_authenticated_user(request: Request) -> AuthenticatedUser | None:
    settings = request.app.state.settings
    verifier = request.app.state.token_verifier
    if not settings.auth_enabled:
        return None
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith("bearer "):
        raise AppError("Authentication is required.", status_code=401, code="UNAUTHENTICATED")
    token = header[7:].strip()
    if not token:
        raise AppError("Authentication is required.", status_code=401, code="UNAUTHENTICATED")
    try:
        user = verifier.verify(token)
    except AppError:
        raise
    request.state.user = user
    return user


def require_admin_user(request: Request, user: AuthenticatedUser | None = None) -> AuthenticatedUser | None:
    settings = request.app.state.settings
    if not settings.auth_enabled:
        return getattr(request.state, "user", None)
    if user is None:
        user = require_authenticated_user(request)
    if user is None or "admin" not in user.groups:
        raise AppError("Administrator privileges are required.", status_code=403, code="FORBIDDEN")
    return user
