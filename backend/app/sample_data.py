"""Local mock seed grounds.

These are demonstration records, not real cricket grounds. Ground names,
addresses and station ids are placeholders. Coordinates are near a real city
centre only so the Open-Meteo adapter can also be tried from the same seed.
"""

from __future__ import annotations

from app.models.ground import GroundCreate

SAMPLE_GROUNDS: list[GroundCreate] = [
    GroundCreate(
        ground_id="sample-ground-blr-1",
        ground_name="Sample Turf Ground 1 (Demo)",
        city="Bengaluru",
        latitude=12.9716,
        longitude=77.5946,
        address="Demo address — not a real venue",
        nearest_monitoring_station_id="MOCK-STN-BLR-01",
    ),
    GroundCreate(
        ground_id="sample-ground-blr-2",
        ground_name="Sample Turf Ground 2 (Demo)",
        city="Bengaluru",
        latitude=12.9352,
        longitude=77.6245,
        address="Demo address — not a real venue",
        nearest_monitoring_station_id="MOCK-STN-BLR-02",
    ),
    GroundCreate(
        ground_id="sample-ground-blr-3",
        ground_name="Sample Turf Ground 3 (Demo)",
        city="Bengaluru",
        latitude=12.9784,
        longitude=77.6408,
        address="Demo address — not a real venue",
        nearest_monitoring_station_id=None,
    ),
]
