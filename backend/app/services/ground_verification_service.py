"""Administrator-controlled verification of discovered cricket facilities."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.errors import AppError, BadRequestError
from app.models.discovery import DiscoveredGround, VerificationStatus
from app.models.ground import Ground, GroundCreate
from app.repositories.base import Repository
from app.utils.datetime_utils import utc_now


VALID_TRANSITIONS = {
    VerificationStatus.DISCOVERED: {
        VerificationStatus.PENDING_VERIFICATION,
        VerificationStatus.VERIFIED,
        VerificationStatus.REJECTED,
        VerificationStatus.NEEDS_INFORMATION,
    },
    VerificationStatus.PENDING_VERIFICATION: {
        VerificationStatus.VERIFIED,
        VerificationStatus.REJECTED,
        VerificationStatus.NEEDS_INFORMATION,
    },
    VerificationStatus.NEEDS_INFORMATION: {
        VerificationStatus.PENDING_VERIFICATION,
        VerificationStatus.VERIFIED,
        VerificationStatus.REJECTED,
    },
    VerificationStatus.VERIFIED: {VerificationStatus.REGISTERED, VerificationStatus.REJECTED},
    VerificationStatus.REJECTED: set(),
    VerificationStatus.REGISTERED: set(),
}


class GroundVerificationService:
    def __init__(self, repository: Repository, *, now_fn=utc_now) -> None:
        self.repository = repository
        self.now_fn = now_fn

    def list_discovered(self, *, status: str | None = None) -> list[DiscoveredGround]:
        return self.repository.list_discovered_grounds(status=status)

    def get_discovered(self, discovery_id: str) -> DiscoveredGround:
        record = self.repository.get_discovered_ground(discovery_id)
        if record is None:
            raise AppError("Discovered facility not found.", status_code=404, code="NOT_FOUND")
        return record

    def _transition(
        self,
        discovery_id: str,
        target: VerificationStatus,
        *,
        admin_sub: str,
        notes: str | None = None,
    ) -> DiscoveredGround:
        record = self.get_discovered(discovery_id)
        if record.verification_status == target:
            if notes is not None and notes != record.verification_notes:
                updated = record.model_copy(update={"verification_notes": notes, "verified_by": admin_sub})
                if self.repository.update_discovered_ground(updated, expected_version=record.version):
                    return self.get_discovered(discovery_id)
            return record
        if target not in VALID_TRANSITIONS.get(record.verification_status, set()):
            raise BadRequestError(
                f"Invalid transition from {record.verification_status.value} to {target.value}.",
                code="INVALID_TRANSITION",
            )
        updated = record.model_copy(
            update={
                "verification_status": target,
                "verification_notes": notes if notes is not None else record.verification_notes,
                "verified_by": admin_sub,
                "verified_at": self.now_fn() if target in (VerificationStatus.VERIFIED, VerificationStatus.REJECTED) else record.verified_at,
            }
        )
        ok = self.repository.update_discovered_ground(updated, expected_version=record.version)
        if not ok:
            raise AppError("Concurrent update conflict.", status_code=409, code="CONFLICT")
        return self.get_discovered(discovery_id)

    def verify(self, discovery_id: str, *, admin_sub: str, notes: str | None = None) -> DiscoveredGround:
        return self._transition(discovery_id, VerificationStatus.VERIFIED, admin_sub=admin_sub, notes=notes)

    def reject(self, discovery_id: str, *, admin_sub: str, notes: str | None = None) -> DiscoveredGround:
        return self._transition(discovery_id, VerificationStatus.REJECTED, admin_sub=admin_sub, notes=notes)

    def request_information(self, discovery_id: str, *, admin_sub: str, notes: str | None = None) -> DiscoveredGround:
        return self._transition(discovery_id, VerificationStatus.NEEDS_INFORMATION, admin_sub=admin_sub, notes=notes)

    def register(self, discovery_id: str, *, admin_sub: str, ground_payload: dict[str, Any]) -> Ground:
        record = self.get_discovered(discovery_id)
        # Idempotency: already registered with an existing ground.
        if record.verification_status == VerificationStatus.REGISTERED and record.registered_ground_id:
            existing = self.repository.get_ground(record.registered_ground_id)
            if existing is not None:
                return existing
        if record.registered_ground_id:
            existing = self.repository.get_ground(record.registered_ground_id)
            if existing is not None:
                return existing
        if record.verification_status != VerificationStatus.VERIFIED:
            raise BadRequestError("Facility must be verified before registration.", code="NOT_VERIFIED")
        body = GroundCreate(**ground_payload)
        # Prefer a previously assigned ground id for crash/concurrency recovery.
        if record.registered_ground_id:
            target_ground_id = record.registered_ground_id
        else:
            target_ground_id = body.ground_id or f"ground-{discovery_id}"
        # If the requested ground_id already exists, return it deterministically.
        existing_by_id = self.repository.get_ground(target_ground_id)
        if existing_by_id is not None:
            ground = existing_by_id
        else:
            ground = Ground(
                ground_id=target_ground_id,
                ground_name=body.ground_name,
                city=body.city,
                latitude=body.latitude,
                longitude=body.longitude,
                address=body.address,
                nearest_monitoring_station_id=body.nearest_monitoring_station_id,
                grass_type=body.grass_type,
                grass_density=body.grass_density,
                ground_elevation_m=body.ground_elevation_m,
                open_sky_exposure=body.open_sky_exposure,
                building_density=body.building_density,
                tree_cover=body.tree_cover,
                shade_level=body.shade_level,
                wind_exposure=body.wind_exposure,
                irrigation_status=body.irrigation_status,
                last_irrigated_at=body.last_irrigated_at,
                soil_type=body.soil_type,
                soil_drainage=body.soil_drainage,
                surface_type=body.surface_type,
                created_at=self.now_fn(),
                updated_at=self.now_fn(),
            )
            ok = self.repository.put_ground(ground, overwrite=False)
            if not ok:
                existing = self.repository.get_ground(target_ground_id)
                if existing is not None:
                    ground = existing
                else:
                    raise AppError("Concurrent registration conflict.", status_code=409, code="CONFLICT")
        # Re-read the discovery record to handle concurrent updates.
        latest = self.get_discovered(discovery_id)
        if latest.registered_ground_id and latest.registered_ground_id != ground.ground_id:
            other = self.repository.get_ground(latest.registered_ground_id)
            if other is not None:
                return other
        if latest.verification_status == VerificationStatus.REGISTERED:
            if latest.registered_ground_id == ground.ground_id:
                return ground
        if latest.verification_status != VerificationStatus.VERIFIED:
            raise BadRequestError("Facility must be verified before registration.", code="NOT_VERIFIED")
        updated = latest.model_copy(
            update={
                "verification_status": VerificationStatus.REGISTERED,
                "registered_ground_id": ground.ground_id,
                "verified_by": admin_sub,
            }
        )
        ok2 = self.repository.update_discovered_ground(updated, expected_version=latest.version)
        if not ok2:
            # Concurrent update; re-read and accept if consistent.
            final = self.repository.get_discovered_ground(discovery_id)
            if final is not None and final.registered_ground_id == ground.ground_id:
                return ground
            if final is not None and final.registered_ground_id:
                other = self.repository.get_ground(final.registered_ground_id)
                if other is not None:
                    return other
        return ground