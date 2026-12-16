"""Consistent JSON response envelopes for every API endpoint."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from starlette.requests import Request

from app.utils.datetime_utils import to_iso, utc_now


def new_request_id() -> str:
    return uuid4().hex


def _request_id(request: Request | None) -> str:
    if request is None:
        return new_request_id()
    return getattr(request.state, "request_id", None) or new_request_id()


def _data_mode(request: Request | None) -> str:
    if request is None:
        return "unknown"
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        return "unknown"
    return "mock" if settings.mock_mode else "live"


def _meta(request: Request | None) -> dict[str, Any]:
    return {
        "request_id": _request_id(request),
        "data_mode": _data_mode(request),
        "generated_at": to_iso(utc_now()),
    }


def success_response(
    request: Request | None,
    data: Any,
    *,
    status_code: int = 200,
    message: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    payload: dict[str, Any] = {"data": jsonable_encoder(data), "meta": _meta(request)}
    if message is not None:
        payload["message"] = message
    return JSONResponse(status_code=status_code, content=payload, headers=headers)


def error_response(
    request: Request | None,
    *,
    status_code: int,
    code: str,
    message: str,
    details: Any = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    payload = {
        "error": {
            "code": code,
            "message": message,
            "details": jsonable_encoder(details),
        },
        "meta": _meta(request),
    }
    return JSONResponse(status_code=status_code, content=payload, headers=headers)
