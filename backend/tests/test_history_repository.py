"""Historical observation and forecast-snapshot repository tests (memory backend)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.repositories.memory_repository import InMemoryRepository
from app.utils.datetime_utils import parse_iso
from tests.conftest import FIXED_NOW, make_ground, make_observed, make_series


def _seed_observations(repo: InMemoryRepository, ground, count: int = 5):
    for index in range(count):
        observed_at = FIXED_NOW + timedelta(hours=index)
        record = make_observed(
            ground,
            aqi=50.0 + index * 10,
            observed_at=observed_at,
            fetched_at=observed_at,
        )
        assert repo.put_observed(record) is True


def test_memory_observations_are_chronological_filtered_and_paginated():
    repo = InMemoryRepository()
    ground = make_ground("g1")
    _seed_observations(repo, ground, 5)

    full = repo.list_observations("g1")
    assert [item.observed_at for item in full.items] == [
        FIXED_NOW + timedelta(hours=index) for index in range(5)
    ]
    assert full.has_more is False
    assert full.next_cursor is None
    # Provenance and validation metadata are preserved.
    assert full.items[0].source == "test_cpcb_observed"
    assert full.items[0].source_type == "observed"
    assert full.items[0].fetched_at == FIXED_NOW
    assert full.items[0].cpcb_aqi == 50.0
    assert full.items[0].pollutant_subindices["PM2.5"] == 50.0

    # start inclusive, end exclusive.
    window = repo.list_observations(
        "g1",
        start=FIXED_NOW + timedelta(hours=1),
        end=FIXED_NOW + timedelta(hours=3),
    )
    assert [item.observed_at for item in window.items] == [
        FIXED_NOW + timedelta(hours=1),
        FIXED_NOW + timedelta(hours=2),
    ]

    collected = []
    cursor = None
    pages = 0
    while True:
        page = repo.list_observations("g1", limit=2, cursor=cursor)
        pages += 1
        collected.extend(page.items)
        cursor = page.next_cursor
        if cursor is None:
            assert page.has_more is False
            break
        assert page.has_more is True
    assert pages == 3
    assert len(collected) == 5
    assert len({item.observed_at for item in collected}) == 5
    assert [item.observed_at for item in collected] == sorted(
        item.observed_at for item in collected
    )

    assert repo.list_observations("missing").items == []
    assert repo.list_observations("missing").has_more is False

    with pytest.raises(ValueError):
        repo.list_observations("g1", cursor="not-a-valid-cursor")
    with pytest.raises(ValueError):
        repo.list_observations(
            "g1",
            start=FIXED_NOW + timedelta(hours=2),
            end=FIXED_NOW + timedelta(hours=1),
        )
    with pytest.raises(ValueError):
        repo.list_observations("g1", limit=0)


def test_memory_forecast_snapshots_preserve_runs_deduplicate_and_paginate():
    repo = InMemoryRepository()
    ground = make_ground("g1")
    run1 = FIXED_NOW - timedelta(hours=2)
    run2 = FIXED_NOW - timedelta(hours=1)
    series1 = make_series(
        ground,
        start=FIXED_NOW,
        hours=3,
        fetched_at=run1,
        pm2_5=10.0,
        ozone=lambda index: None if index == 0 else 50.0,
    )
    assert repo.put_forecast_series(series1, expires_at=1790000000) == 3
    snapshots = repo.list_forecast_snapshots("g1")
    assert len(snapshots.items) == 3
    first = snapshots.items[0]
    assert first.forecast_run_at == run1
    assert first.fetched_at == run1
    assert first.source == series1.source
    assert first.source_type == "modelled_forecast"
    assert first.hourly_units["pm2_5"] == "µg/m³"
    assert first.model_metadata == series1.model_metadata
    # The first target slot (index 0) is missing O3 and stays null, never zero.
    assert first.ozone is None
    assert first.warnings
    assert first.validation_status.value == "partially_valid"

    # Re-ingesting the same run does not duplicate or overwrite the snapshot.
    changed = make_series(
        ground, start=FIXED_NOW, hours=3, fetched_at=run1, pm2_5=999.0
    )
    repo.put_forecast_series(changed, expires_at=1790000000)
    snapshots = repo.list_forecast_snapshots("g1")
    assert len(snapshots.items) == 3
    assert snapshots.items[0].pm2_5 == 10.0  # historical snapshot kept
    assert repo.get_forecast_series("g1").slots[0].pm2_5 == 999.0  # current updated

    series2 = make_series(
        ground,
        start=FIXED_NOW,
        hours=4,
        fetched_at=run2,
        pm2_5=lambda index: 20.0 + index,
    )
    repo.put_forecast_series(series2, expires_at=1790000000)
    assert len(repo.get_forecast_series("g1").slots) == 4  # current replaced
    all_snapshots = repo.list_forecast_snapshots("g1")
    assert len(all_snapshots.items) == 7  # old snapshot history preserved
    assert [(item.forecast_at, item.forecast_run_at) for item in all_snapshots.items] == sorted(
        (item.forecast_at, item.forecast_run_at) for item in all_snapshots.items
    )

    # Filter by target time range (start inclusive, end exclusive).
    target_window = repo.list_forecast_snapshots(
        "g1",
        start=FIXED_NOW + timedelta(hours=1),
        end=FIXED_NOW + timedelta(hours=3),
    )
    assert len(target_window.items) == 4
    assert all(
        FIXED_NOW + timedelta(hours=1) <= item.forecast_at < FIXED_NOW + timedelta(hours=3)
        for item in target_window.items
    )

    # Filter by forecast generation/run timestamp.
    run2_items = repo.list_forecast_snapshots("g1", forecast_run_at=run2)
    assert len(run2_items.items) == 4
    assert all(item.forecast_run_at == run2 for item in run2_items.items)
    assert all(item.fetched_at == run2 for item in run2_items.items)

    # Pagination follows the composite (forecast_at, forecast_run_at) order.
    collected = []
    cursor = None
    while True:
        page = repo.list_forecast_snapshots("g1", limit=2, cursor=cursor)
        collected.extend(page.items)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert len(collected) == 7
    assert len({(item.forecast_at, item.forecast_run_at) for item in collected}) == 7

    assert repo.list_forecast_snapshots("missing").items == []
    with pytest.raises(ValueError):
        repo.list_forecast_snapshots("g1", cursor="bad")
    with pytest.raises(ValueError):
        repo.list_forecast_snapshots("g1", limit=0)


def test_memory_snapshot_cursor_is_utc_and_rejects_bad_ranges():
    repo = InMemoryRepository()
    ground = make_ground("g1")
    series = make_series(ground, hours=2, fetched_at=FIXED_NOW)
    repo.put_forecast_series(series)
    page = repo.list_forecast_snapshots("g1", limit=1)
    assert page.next_cursor is not None
    # Cursor is opaque, but still decodes safely through the shared helper.
    from app.repositories.history import decode_snapshot_cursor

    after = decode_snapshot_cursor(page.next_cursor)
    assert parse_iso(after.split("#")[0]).tzinfo is not None
    with pytest.raises(ValueError):
        repo.list_forecast_snapshots(
            "g1",
            start=FIXED_NOW + timedelta(hours=2),
            end=FIXED_NOW + timedelta(hours=1),
        )


def test_memory_empty_forecast_series_stores_no_snapshots():
    repo = InMemoryRepository()
    ground = make_ground("g1")
    empty = make_series(
        ground,
        hours=1,
        pm2_5=[None],
        pm10=[None],
        ozone=[None],
        nitrogen_dioxide=[None],
    )
    assert repo.put_forecast_series(empty) == 0
    assert repo.list_forecast_snapshots("g1").items == []
