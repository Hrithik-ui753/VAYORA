"""REST endpoints for Clear Air Window."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query, Request, status

from app.api.auth import require_admin_user, require_authenticated_user
from app.errors import AppError, BadRequestError
from app.models.ground import GROUND_ID_PATTERN, GroundCreate
from app.models.recommendation import NotificationSubscriptionRequest
from app.services.notification_service import LOCAL_OWNER_SUB
from app.utils.datetime_utils import to_iso, utc_now
from app.utils.response import success_response

router = APIRouter()


def _container(request: Request):
    return request.app.state.container


def _subscription_response(subscription, *, can_unsubscribe: bool) -> dict:
    data = subscription.model_dump(mode="json", exclude={"owner_sub"})
    data["can_unsubscribe"] = can_unsubscribe
    return data


def _parse_ground_ids(raw: str) -> list[str]:
    ids: list[str] = []
    for item in raw.split(","):
        cleaned = item.strip()
        if cleaned and cleaned not in ids:
            ids.append(cleaned)
    return ids


@router.get("/health", tags=["system"], summary="Service health and runtime mode")
def health(request: Request):
    container = _container(request)
    settings = container.settings
    if settings.mock_mode:
        forecast_provider = "mock_synthetic"
        observed_provider = "mock_synthetic"
        observed_configured = True
    else:
        forecast_provider = "open_meteo_air_quality_api (modelled forecast)"
        observed_provider = "cpcb_ogd_realtime_aqi (observed, Indian CPCB scale)"
        observed_configured = settings.cpcb_credentials_configured
    return success_response(
        request,
        {
            "status": "ok",
            "service": settings.app_name,
            "version": settings.app_version,
            "environment": settings.app_env,
            "data_mode": "mock" if settings.mock_mode else "live",
            "mock_mode": settings.mock_mode,
            "storage_backend": settings.storage_backend,
            "forecast_provider": forecast_provider,
            "observed_provider": observed_provider,
            "observed_provider_configured": observed_configured,
            "capabilities": {
                "comparison": True,
                "practice_windows": True,
                "notifications": True,
                "notifications_transport": "mock_log" if settings.mock_mode else "sns",
            },
            "time_utc": to_iso(utc_now()),
            "disclaimer": (
                "Forecast values are modelled estimates, not measured readings. "
                "Ground scores are comparative planning indicators, not medical safety ratings."
            ),
        },
    )


@router.get("/grounds", tags=["grounds"], summary="List registered cricket grounds")
def list_grounds(
    request: Request,
    city: str | None = Query(default=None, max_length=80, description="Optional city filter"),
):
    container = _container(request)
    city_filter = city.strip() if city is not None else None
    if city is not None and not city_filter:
        raise BadRequestError("city must not be blank.", code="INVALID_CITY")
    grounds = container.ground_service.list_grounds(city=city_filter)
    return success_response(
        request,
        {
            "count": len(grounds),
            "city": city_filter,
            "grounds": [ground.model_dump(mode="json") for ground in grounds],
        },
    )


@router.post(
    "/grounds",
    tags=["grounds"],
    summary="Register a cricket ground",
    status_code=status.HTTP_201_CREATED,
)
def create_ground(request: Request, payload: GroundCreate):
    require_admin_user(request)
    container = _container(request)
    ground = container.ground_service.add_ground(payload)
    return success_response(
        request,
        ground.model_dump(mode="json"),
        status_code=status.HTTP_201_CREATED,
        message="Ground created. Run ingestion to collect air-quality data for it.",
    )


# This route must stay before /grounds/{ground_id}.
@router.get("/grounds/compare", tags=["intelligence"], summary="Compare grounds by Ground Intelligence Score")
def compare_grounds(
    request: Request,
    ground_ids: str = Query(
        ...,
        max_length=1000,
        description="Comma-separated ground ids. At least two unique ids are required.",
        examples=["sample-ground-blr-1,sample-ground-blr-2"],
    ),
):
    container = _container(request)
    ids = _parse_ground_ids(ground_ids)
    invalid_ids = [item for item in ids if not GROUND_ID_PATTERN.match(item)]
    if invalid_ids:
        raise BadRequestError(
            "ground_ids contains an invalid ground id.",
            details={"invalid_ground_ids": invalid_ids},
            code="INVALID_GROUND_IDS",
        )
    if len(ids) < 2:
        raise BadRequestError(
            "Provide at least two unique ground ids in ground_ids.",
            details={"received": ids},
            code="INVALID_GROUND_IDS",
        )
    if len(ids) > container.settings.max_compare_grounds:
        raise BadRequestError(
            f"At most {container.settings.max_compare_grounds} grounds can be compared in one request.",
            details={"count": len(ids), "max": container.settings.max_compare_grounds},
            code="TOO_MANY_GROUNDS",
        )
    grounds = container.ground_service.require_grounds(ids)
    result = container.intelligence_service.compare_grounds(grounds)
    return success_response(request, result.model_dump(mode="json"))


@router.get("/grounds/{ground_id}", tags=["grounds"], summary="Get one registered ground")
def get_ground(request: Request, ground_id: str = Path(..., pattern=GROUND_ID_PATTERN.pattern)):
    container = _container(request)
    ground = container.ground_service.get_ground(ground_id)
    return success_response(request, ground.model_dump(mode="json"))


@router.get("/air-quality/{ground_id}", tags=["air-quality"], summary="Observed AQI and hourly forecast for a ground")
def get_air_quality(
    request: Request,
    ground_id: str = Path(..., pattern=GROUND_ID_PATTERN.pattern),
    hours: int = Query(default=48, ge=1, le=48, description="Forecast horizon in hours, 1 to 48"),
):
    container = _container(request)
    ground = container.ground_service.get_ground(ground_id)
    data = container.intelligence_service.get_air_quality(ground, hours=hours)
    return success_response(request, data)


@router.get(
    "/practice-windows/{ground_id}",
    tags=["intelligence"],
    summary="Rank hourly slots and contiguous practice windows for a ground",
)
def get_practice_windows(
    request: Request,
    ground_id: str = Path(..., pattern=GROUND_ID_PATTERN.pattern),
    hours: int | None = Query(
        default=None, ge=6, le=48, description="Horizon in hours (default from server settings, normally 24)"
    ),
    window_hours: int | None = Query(
        default=None, ge=1, le=6, description="Length of each contiguous window in hours (default 3)"
    ),
    limit: int | None = Query(default=None, ge=1, le=10, description="Number of best windows to return (default 5)"),
):
    container = _container(request)
    settings = container.settings
    ground = container.ground_service.get_ground(ground_id)
    resolved_horizon = hours if hours is not None else settings.default_practice_horizon_hours
    resolved_window = window_hours if window_hours is not None else settings.default_window_hours
    resolved_limit = limit if limit is not None else settings.default_window_limit
    if resolved_horizon > settings.max_practice_horizon_hours:
        raise BadRequestError(
            f"hours must not exceed {settings.max_practice_horizon_hours}.",
            details={"hours": resolved_horizon, "max": settings.max_practice_horizon_hours},
            code="INVALID_HORIZON",
        )
    if resolved_window > resolved_horizon:
        raise BadRequestError(
            "window_hours must not exceed hours.",
            details={"window_hours": resolved_window, "hours": resolved_horizon},
            code="INVALID_WINDOW",
        )
    result = container.intelligence_service.practice_windows(
        ground,
        horizon_hours=resolved_horizon,
        window_hours=resolved_window,
        limit=resolved_limit,
    )
    return success_response(request, result.model_dump(mode="json"))


@router.get("/recommendations", tags=["intelligence"], summary="City-level ground ranking with best practice windows")
def get_recommendations(
    request: Request,
    city: str = Query(
        ...,
        min_length=1,
        max_length=80,
        description="City name; matching is normalized for case and spacing",
    ),
):
    container = _container(request)
    city_clean = city.strip()
    if not city_clean:
        raise BadRequestError("city must not be blank.", code="INVALID_CITY")
    result = container.intelligence_service.city_recommendations(city_clean)
    return success_response(request, result.model_dump(mode="json"))


@router.post(
    "/notifications/subscribe",
    tags=["notifications"],
    summary="Save notification preferences for a ground",
    status_code=status.HTTP_201_CREATED,
)
def subscribe_notifications(request: Request, payload: NotificationSubscriptionRequest):
    container = _container(request)
    settings = container.settings
    if settings.auth_enabled:
        user = require_authenticated_user(request)
        if user is None:
            raise AppError("Authentication is required.", status_code=401, code="UNAUTHENTICATED")
        owner_sub = user.sub
        is_admin = "admin" in user.groups
        if user.email is not None and payload.email.lower() != user.email.lower() and not is_admin:
            raise AppError("You cannot manage another user's notification preferences.", status_code=403, code="FORBIDDEN")
    else:
        owner_sub = LOCAL_OWNER_SUB
        is_admin = False
    subscription = container.notification_service.subscribe(
        payload, owner_sub=owner_sub, is_admin=is_admin
    )
    can_unsubscribe = is_admin or (subscription.owner_sub is not None and subscription.owner_sub == owner_sub)
    return success_response(
        request,
        _subscription_response(subscription, can_unsubscribe=can_unsubscribe),
        status_code=status.HTTP_201_CREATED,
        message=(
            "Notification preference saved. The first evaluation records a baseline without sending an alert. "
            "Later alerts are sent only for a material change and respect the cooldown."
        ),
    )


@router.delete(
    "/notifications/subscribe/{ground_id}",
    tags=["notifications"],
    summary="Unsubscribe a notification preference for a ground",
)
def unsubscribe_notifications(
    request: Request,
    ground_id: str = Path(..., pattern=GROUND_ID_PATTERN.pattern),
    email: str | None = Query(
        default=None,
        max_length=254,
        description="Admin-only target email address. Non-admin callers may only manage their own preference.",
    ),
):
    container = _container(request)
    settings = container.settings
    if settings.auth_enabled:
        user = require_authenticated_user(request)
        if user is None:
            raise AppError("Authentication is required.", status_code=401, code="UNAUTHENTICATED")
        owner_sub = user.sub
        is_admin = "admin" in user.groups
        verified_email = user.email
        if email and not is_admin:
            raise AppError(
                "Only administrators can manage another user's notification preference.",
                status_code=403,
                code="FORBIDDEN",
            )
        target_email = email.strip() if is_admin and email else None
    else:
        owner_sub = LOCAL_OWNER_SUB
        is_admin = False
        verified_email = None
        target_email = None
    subscription = container.notification_service.unsubscribe(
        ground_id=ground_id,
        owner_sub=owner_sub,
        verified_email=verified_email,
        target_email=target_email,
        is_admin=is_admin,
    )
    can_unsubscribe = is_admin or (subscription.owner_sub is not None and subscription.owner_sub == owner_sub)
    return success_response(
        request,
        _subscription_response(subscription, can_unsubscribe=can_unsubscribe),
        message="Notification preference is inactive and will not receive further alerts.",
    )
