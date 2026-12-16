"""Application-level errors that map to HTTP responses."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        code: str = "BAD_REQUEST",
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details


class BadRequestError(AppError):
    def __init__(self, message: str, *, details: Any = None, code: str = "BAD_REQUEST") -> None:
        super().__init__(message, status_code=400, code=code, details=details)


class NotFoundError(AppError):
    def __init__(self, message: str, *, details: Any = None, code: str = "NOT_FOUND") -> None:
        super().__init__(message, status_code=404, code=code, details=details)


class ConflictError(AppError):
    def __init__(self, message: str, *, details: Any = None, code: str = "CONFLICT") -> None:
        super().__init__(message, status_code=409, code=code, details=details)


class ServiceUnavailableError(AppError):
    def __init__(self, message: str, *, details: Any = None, code: str = "SERVICE_UNAVAILABLE") -> None:
        super().__init__(message, status_code=503, code=code, details=details)
