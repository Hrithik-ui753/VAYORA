"""Lambda handler for scheduled and manual ingestion."""

from __future__ import annotations

import json
from typing import Any

from app.config import get_settings
from app.container import build_container
from app.errors import AppError
from app.utils.logging import configure_logging, get_logger

logger = get_logger(__name__)


def _extract_ground_id(event: Any) -> str | None:
    if not isinstance(event, dict):
        return None
    direct = event.get("ground_id")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    detail = event.get("detail")
    if isinstance(detail, dict):
        nested = detail.get("ground_id")
        if isinstance(nested, str) and nested.strip():
            return nested.strip()
    return None


def handler(event: Any = None, context: Any = None) -> dict[str, Any]:
    """EventBridge Scheduler payloads are empty; a manual invocation may pass {"ground_id": "..."}."""
    settings = get_settings()
    configure_logging(settings.log_level)
    container = build_container(settings)
    ground_id = _extract_ground_id(event)
    try:
        result = container.ingestion_service.run(ground_id=ground_id)
        result["status"] = "completed" if result["forecast_failed"] == 0 else "completed_with_errors"
        return result
    except AppError as exc:
        logger.error(
            "ingestion_request_failed",
            extra={
                "event": "ingestion_request_failed",
                "code": exc.code,
                "message": exc.message,
                "ground_id": ground_id,
            },
        )
        return {"status": "failed", "error": {"code": exc.code, "message": exc.message}}


if __name__ == "__main__":
    # Local demo run. In mock mode the in-memory repository is seeded first.
    local_settings = get_settings()
    local_container = build_container(local_settings)
    local_container.seed_mock_if_needed()
    summary = local_container.ingestion_service.run()
    print(json.dumps(summary, indent=2, default=str))
