"""FastAPI application for local development and the Lambda API handler."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes import router
from app.config import Settings, get_settings
from app.container import Container, build_container
from app.errors import AppError
from app.utils.logging import configure_logging, get_logger
from app.utils.response import error_response, new_request_id

logger = get_logger(__name__)


def _validation_details(exc: RequestValidationError) -> list[dict]:
    details: list[dict] = []
    for error in exc.errors():
        details.append(
            {
                "loc": list(error.get("loc", [])),
                "msg": str(error.get("msg", "Invalid value")),
                "type": str(error.get("type", "value_error")),
            }
        )
    return details


def create_app(
    settings: Settings | None = None,
    container: Container | None = None,
    token_verifier=None,
) -> FastAPI:
    resolved_settings = settings or (container.settings if container is not None else get_settings())
    configure_logging(resolved_settings.log_level)
    app_container = container or build_container(resolved_settings)
    if container is None:
        app_container.seed_mock_if_needed()

    from app.services.auth import TokenVerifier

    resolved_verifier = token_verifier or TokenVerifier(resolved_settings)

    docs_enabled = resolved_settings.api_docs_enabled
    app = FastAPI(
        title="Clear Air Window API",
        version=resolved_settings.app_version,
        description=(
            "Environmental intelligence backend for cricket practice planning. "
            "Forecast data is modelled, not measured. Observed CPCB AQI uses the Indian CPCB scale. "
            "Ground scores are comparative planning indicators, not medical safety ratings."
        ),
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.state.docs_enabled = docs_enabled
    app.state.settings = resolved_settings
    app.state.container = app_container
    app.state.token_verifier = resolved_verifier

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Accept", "Authorization", "Content-Type", "X-Request-ID"],
    )

    # Reject oversized request bodies before they reach route handlers.
    @app.middleware("http")
    async def request_size_limit_middleware(request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > 1_048_576:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "error": {
                                "code": "REQUEST_TOO_LARGE",
                                "message": "Request body exceeds the 1 MiB limit.",
                                "details": None,
                            },
                            "meta": {"request_id": getattr(request.state, "request_id", None) or new_request_id()},
                        },
                    )
            except ValueError:
                pass
        return await call_next(request)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request.state.request_id = request.headers.get("X-Request-ID") or new_request_id()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        return error_response(
            request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        return error_response(
            request,
            status_code=422,
            code="VALIDATION_ERROR",
            message="Request validation failed.",
            details=_validation_details(exc),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException):
        code_map = {400: "BAD_REQUEST", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
        return error_response(
            request,
            status_code=exc.status_code,
            code=code_map.get(exc.status_code, "HTTP_ERROR"),
            message=str(exc.detail),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception):
        logger.exception(
            "unhandled_api_error",
            extra={"event": "unhandled_api_error", "request_id": getattr(request.state, "request_id", None)},
        )
        return error_response(
            request,
            status_code=500,
            code="INTERNAL_ERROR",
            message="An unexpected server error occurred.",
        )

    app.include_router(router)

    @app.get("/", include_in_schema=False)
    def root(request: Request):
        payload = {"service": resolved_settings.app_name, "health": "/health"}
        if docs_enabled:
            payload["docs"] = "/docs"
        return JSONResponse(payload)

    return app


# Module-level app for `uvicorn app.main:app`. Lambda uses app.handlers.recommendation_handler.
app = create_app()
