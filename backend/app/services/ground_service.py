"""Ground registry service."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from app.errors import ConflictError, NotFoundError
from app.models.ground import Ground, GroundCreate
from app.repositories.base import Repository
from app.utils.datetime_utils import utc_now


class GroundService:
    def __init__(self, repository: Repository, *, now_fn=utc_now) -> None:
        self.repository = repository
        self.now_fn = now_fn

    def add_ground(self, payload: GroundCreate | dict[str, Any]) -> Ground:
        if isinstance(payload, dict):
            payload = GroundCreate.model_validate(payload)
        ground_id = payload.ground_id or f"gnd-{uuid4().hex[:10]}"
        if self.repository.get_ground(ground_id) is not None:
            raise ConflictError(
                f"A ground with ground_id '{ground_id}' already exists.",
                details={"ground_id": ground_id},
                code="GROUND_ALREADY_EXISTS",
            )
        now = self.now_fn()
        ground = Ground(
            **payload.model_dump(exclude={"ground_id"}),
            ground_id=ground_id,
            created_at=now,
            updated_at=now,
        )
        created = self.repository.put_ground(ground, overwrite=False)
        if not created:
            raise ConflictError(
                f"A ground with ground_id '{ground_id}' already exists.",
                details={"ground_id": ground_id},
                code="GROUND_ALREADY_EXISTS",
            )
        return ground

    def list_grounds(self, city: str | None = None) -> list[Ground]:
        return self.repository.list_grounds(city=city)

    def get_ground(self, ground_id: str) -> Ground:
        ground = self.repository.get_ground(ground_id)
        if ground is None:
            raise NotFoundError(
                f"Ground '{ground_id}' was not found.",
                details={"ground_id": ground_id},
                code="GROUND_NOT_FOUND",
            )
        return ground

    def require_grounds(self, ground_ids: list[str]) -> list[Ground]:
        grounds: list[Ground] = []
        missing: list[str] = []
        for ground_id in ground_ids:
            ground = self.repository.get_ground(ground_id)
            if ground is None:
                missing.append(ground_id)
            else:
                grounds.append(ground)
        if missing:
            raise NotFoundError(
                "One or more requested grounds were not found.",
                details={"missing_ground_ids": missing},
                code="GROUND_NOT_FOUND",
            )
        return grounds
