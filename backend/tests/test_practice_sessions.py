"""Backend tests for Phase 6.2 practice session planning and replanning."""

from __future__ import annotations

import datetime as dt
import re
from datetime import timedelta

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.config import Settings
from app.container import build_container
from app.errors import AppError
from app.main import create_app
from app.models.practice_session import PracticeSessionCreate
from app.repositories.memory_repository import InMemoryRepository
from app.services.auth import TokenVerifier
from app.services.notification_service import LOCAL_OWNER_SUB
from app.utils.datetime_utils import parse_iso
from tests.conftest import FIXED_NOW, make_ground, make_series

UTC = dt.timezone.utc


@pytest.fixture
def session_env():
    settings = Settings(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=False,
        storage_backend="memory",
        log_level="CRITICAL",
    )
    repo = InMemoryRepository()
    container = build_container(settings, repository=repo, now_fn=lambda: FIXED_NOW)
    ground = make_ground("g1", ground_name="Alpha Ground")
    repo.put_ground(ground)
    repo.put_forecast_series(
        make_series(ground, start=FIXED_NOW, hours=48, fetched_at=FIXED_NOW)
    )
    application = create_app(settings, container=container)
    with TestClient(application) as client:
        yield client, repo, ground, container


def _create_session(
    client,
    *,
    ground_id: str = "g1",
    start: dt.datetime | None = None,
    duration_hours: int = 2,
    practice_type: str = "batting",
    headers: dict[str, str] | None = None,
):
    payload = {
        "ground_id": ground_id,
        "planned_start": (start or (FIXED_NOW + timedelta(hours=2))).isoformat(),
        "duration_hours": duration_hours,
        "practice_type": practice_type,
    }
    return client.post("/practice-sessions", json=payload, headers=headers or {})


def _assert_no_owner_leak(value) -> None:
    if isinstance(value, dict):
        assert "owner_sub" not in value
        for item in value.values():
            _assert_no_owner_leak(item)
    elif isinstance(value, list):
        for item in value:
            _assert_no_owner_leak(item)


def test_create_session_returns_plan_evaluation_and_recommendations(session_env):
    client, repo, ground, _ = session_env
    response = _create_session(client)
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"data", "meta", "message"}
    data = body["data"]
    _assert_no_owner_leak(data)

    session = data["session"]
    assert session["session_id"].startswith("ps_")
    assert session["ground_id"] == "g1"
    assert session["ground_name"] == "Alpha Ground"
    assert parse_iso(session["planned_start"]) == FIXED_NOW + timedelta(hours=2)
    assert parse_iso(session["planned_end"]) == FIXED_NOW + timedelta(hours=4)
    assert parse_iso(session["original_planned_start"]) == FIXED_NOW + timedelta(hours=2)
    assert parse_iso(session["original_planned_end"]) == FIXED_NOW + timedelta(hours=4)
    assert session["duration_hours"] == 2
    assert session["practice_type"] == "batting"
    assert session["status"] == "planned"
    assert session["version"] == 1
    assert session["replan_count"] == 0
    assert session["replan_history"] == []
    assert session["planned_date"] == "2026-12-16"
    assert session["preferred_start_time"] == "13:30"

    stored = repo.get_practice_session(LOCAL_OWNER_SUB, session["session_id"])
    assert stored is not None
    assert stored.owner_sub == LOCAL_OWNER_SUB

    evaluation = data["evaluation"]
    assert evaluation["available"] is True
    assert evaluation["status"] == "available"
    assert evaluation["score"] is not None and 0.0 <= evaluation["score"] <= 100.0
    assert evaluation["confidence"]["confidence_level"] in {"high", "medium", "low", "very_low", "unknown"}
    assert evaluation["data_freshness"]["available"] is True
    assert evaluation["data_freshness"]["is_stale"] is False
    assert evaluation["data_freshness"]["fetched_at"] is not None
    assert evaluation["missing_data"] == []
    assert evaluation["stale_data"] == []
    assert "not a medical safety claim" in evaluation["explanation"].lower()
    assert "modelled" in evaluation["explanation"].lower()
    assert "not measured" in evaluation["explanation"].lower()

    recommendations = data["recommendations"]
    assert recommendations["duration_hours"] == 2
    assert recommendations["available"] is True
    assert recommendations["windows"]
    for window in recommendations["windows"]:
        start = parse_iso(window["start"])
        end = parse_iso(window["end"])
        assert start > FIXED_NOW
        assert end - start == timedelta(hours=2)
        assert window["hourly_slot_count"] == 2
        assert window["explanation"]
        assert "confidence" in window
    assert recommendations["data_freshness"]["is_stale"] is False
    assert any("CPCB" in note for note in recommendations["notes"])
    assert any("not medical safety" in note.lower() for note in recommendations["notes"])


def test_create_session_rejects_unaligned_start_and_does_not_store(session_env):
    client, repo, _, _ = session_env
    for start in (
        FIXED_NOW + timedelta(hours=2, minutes=15),
        FIXED_NOW + timedelta(hours=2, seconds=30),
    ):
        response = _create_session(client, start=start)
        assert response.status_code == 400
        error = response.json()["error"]
        assert error["code"] == "PLANNED_START_NOT_ALIGNED"
        assert "align" in error["message"].lower()
        assert "hourly forecast slot boundary" in error["message"].lower()
        assert error["details"]["required_minute_in_ist"] == 30
        assert error["details"]["required_minute_in_utc"] == 0
    assert repo.list_practice_sessions(LOCAL_OWNER_SUB) == []


def test_create_session_alignment_uses_stored_forecast_grid(session_env):
    client, repo, ground, _ = session_env
    # UTC :30 slots correspond to IST :00 local hour stamps (real Open-Meteo grid).
    repo.put_forecast_series(
        make_series(
            ground,
            start=FIXED_NOW + timedelta(minutes=30),
            hours=48,
            fetched_at=FIXED_NOW,
        )
    )

    misaligned = _create_session(client, start=FIXED_NOW + timedelta(hours=2))
    assert misaligned.status_code == 400
    error = misaligned.json()["error"]
    assert error["code"] == "PLANNED_START_NOT_ALIGNED"
    assert error["details"]["required_minute_in_ist"] == 0
    assert error["details"]["required_minute_in_utc"] == 30

    aligned = _create_session(client, start=FIXED_NOW + timedelta(hours=2, minutes=30))
    assert aligned.status_code == 201
    data = aligned.json()["data"]
    assert data["session"]["preferred_start_time"] == "14:00"
    assert data["evaluation"]["available"] is True
    assert data["evaluation"]["status"] == "available"
    assert repo.list_practice_sessions(LOCAL_OWNER_SUB)


def test_create_session_without_forecast_allows_unaligned_start_and_reports_unavailable(
    session_env,
):
    client, repo, _, _ = session_env
    repo.put_ground(make_ground("g2", ground_name="No Forecast Ground"))
    response = _create_session(
        client,
        ground_id="g2",
        start=FIXED_NOW + timedelta(hours=2, minutes=15),
    )
    assert response.status_code == 201
    data = response.json()["data"]
    assert data["evaluation"]["available"] is False
    assert data["evaluation"]["status"] == "unavailable"
    assert data["recommendations"]["available"] is False


def test_create_session_validation_rules(session_env):
    client, _, _, _ = session_env

    past = _create_session(client, start=FIXED_NOW - timedelta(hours=1))
    assert past.status_code == 400
    assert past.json()["error"]["code"] == "PLANNED_START_IN_PAST"
    assert "future" in past.json()["error"]["message"].lower()

    now_start = _create_session(client, start=FIXED_NOW)
    assert now_start.status_code == 400
    assert now_start.json()["error"]["code"] == "PLANNED_START_IN_PAST"

    too_far = _create_session(client, start=FIXED_NOW + timedelta(days=15))
    assert too_far.status_code == 400
    assert too_far.json()["error"]["code"] == "PLANNED_START_TOO_FAR"

    for bad_duration in (0, 7):
        response = client.post(
            "/practice-sessions",
            json={
                "ground_id": "g1",
                "planned_start": (FIXED_NOW + timedelta(hours=2)).isoformat(),
                "duration_hours": bad_duration,
            },
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_type = client.post(
        "/practice-sessions",
        json={
            "ground_id": "g1",
            "planned_start": (FIXED_NOW + timedelta(hours=2)).isoformat(),
            "duration_hours": 2,
            "practice_type": "swimming",
        },
    )
    assert bad_type.status_code == 422

    naive = client.post(
        "/practice-sessions",
        json={
            "ground_id": "g1",
            "planned_start": "2026-12-16T08:00:00",
            "duration_hours": 2,
        },
    )
    assert naive.status_code == 422

    owner_injection = client.post(
        "/practice-sessions",
        json={
            "ground_id": "g1",
            "planned_start": (FIXED_NOW + timedelta(hours=2)).isoformat(),
            "duration_hours": 2,
            "owner_sub": "attacker",
        },
    )
    assert owner_injection.status_code == 422

    bad_ground_id = _create_session(client, ground_id="BAD ID")
    assert bad_ground_id.status_code == 422

    missing_ground = _create_session(client, ground_id="missing-ground")
    assert missing_ground.status_code == 404
    assert missing_ground.json()["error"]["code"] == "GROUND_NOT_FOUND"


def test_recommendations_respect_requested_duration(session_env):
    client, _, _, _ = session_env
    response = client.get("/practice-sessions/recommendations?ground_id=g1&duration_hours=4")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["ground_id"] == "g1"
    assert data["duration_hours"] == 4
    assert data["horizon_hours"] == 48
    assert data["available"] is True
    assert data["windows"]
    for window in data["windows"]:
        assert parse_iso(window["end"]) - parse_iso(window["start"]) == timedelta(hours=4)
        assert window["hourly_slot_count"] == 4
    assert data["explanation"]
    assert data["confidence"]["confidence_level"] != "unknown"
    assert "fetched_at" in data["data_freshness"]

    assert client.get("/practice-sessions/recommendations?ground_id=g1&duration_hours=7").status_code == 422
    missing = client.get("/practice-sessions/recommendations?ground_id=missing-ground")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "GROUND_NOT_FOUND"


def _put_clean_first_hour_series(repo, ground):
    """Hour 0 (already started at FIXED_NOW) is perfect; all future hours are poor."""
    repo.put_forecast_series(
        make_series(
            ground,
            start=FIXED_NOW,
            hours=48,
            fetched_at=FIXED_NOW,
            pm2_5=lambda index: 0.0 if index == 0 else 120.0,
            pm10=lambda index: 0.0 if index == 0 else 250.0,
            ozone=lambda index: 0.0 if index == 0 else 200.0,
            nitrogen_dioxide=lambda index: 0.0 if index == 0 else 100.0,
        )
    )


def test_recommendations_exclude_started_windows_before_ranking_and_explanation_matches(
    session_env,
):
    client, repo, ground, _ = session_env
    _put_clean_first_hour_series(repo, ground)

    response = client.get("/practice-sessions/recommendations?ground_id=g1&duration_hours=1")
    assert response.status_code == 200
    data = response.json()["data"]
    windows = data["windows"]
    assert len(windows) == 5
    starts = [parse_iso(window["start"]) for window in windows]
    assert all(start > FIXED_NOW for start in starts)
    assert starts[0] == FIXED_NOW + timedelta(hours=1)
    assert starts == sorted(starts)
    assert [window["rank"] for window in windows] == [1, 2, 3, 4, 5]
    assert all(window["score"] == 0.0 for window in windows)

    explanation = data["explanation"]
    # The excluded 06:00 UTC (11:30 IST) clean hour must not be described as the best window.
    assert explanation.startswith(
        "Best window starts 16 Dec 12:30 IST and ends 13:30 IST, scoring 0.00/100."
    )
    assert "11:30" not in explanation
    assert "100.00/100" not in explanation
    top_match = re.search(r"the top (\d+) non-overlapping window\(s\) are shown", explanation)
    assert top_match is not None
    assert int(top_match.group(1)) == len(windows)
    ranked_match = re.search(r"ranked (\d+) contiguous 1-hour window\(s\)", explanation)
    assert ranked_match is not None
    assert int(ranked_match.group(1)) == 47


def test_started_window_cannot_crowd_out_future_overlapping_window(session_env):
    client, repo, ground, _ = session_env
    repo.put_forecast_series(
        make_series(
            ground,
            start=FIXED_NOW,
            hours=48,
            fetched_at=FIXED_NOW,
            pm2_5=lambda index: 0.0 if index == 0 else (60.0 if index in (1, 2) else 120.0),
            pm10=lambda index: 0.0 if index == 0 else (125.0 if index in (1, 2) else 250.0),
            ozone=lambda index: 0.0 if index == 0 else (100.0 if index in (1, 2) else 200.0),
            nitrogen_dioxide=lambda index: (
                0.0 if index == 0 else (50.0 if index in (1, 2) else 100.0)
            ),
        )
    )

    response = client.get("/practice-sessions/recommendations?ground_id=g1&duration_hours=2")
    assert response.status_code == 200
    data = response.json()["data"]
    windows = data["windows"]
    starts = [parse_iso(window["start"]) for window in windows]
    # The best future 2-hour window (07:00-09:00 UTC) overlaps the already-started
    # 06:00-08:00 window. With pre-ranking filtering it must be returned as rank 1
    # instead of being skipped by non-overlap against the excluded past window.
    assert len(windows) == 5
    assert starts[0] == FIXED_NOW + timedelta(hours=1)
    assert starts == [
        FIXED_NOW + timedelta(hours=offset) for offset in (1, 3, 5, 7, 9)
    ]
    assert windows[0]["rank"] == 1
    assert windows[0]["score"] == 50.0
    assert "Best window starts 16 Dec 12:30 IST" in data["explanation"]
    assert "scoring 50.00/100" in data["explanation"]


def test_replan_alternatives_exclude_past_and_original_start_before_ranking(session_env):
    client, repo, ground, _ = session_env
    _put_clean_first_hour_series(repo, ground)
    planned_start = FIXED_NOW + timedelta(hours=2)
    created = _create_session(client, start=planned_start, duration_hours=2)
    assert created.status_code == 201
    session_id = created.json()["data"]["session"]["session_id"]

    evaluated = client.post(f"/practice-sessions/{session_id}/replan")
    assert evaluated.status_code == 200
    data = evaluated.json()["data"]
    alternatives = data["alternatives"]
    assert len(alternatives) == 5
    assert [alternative["rank"] for alternative in alternatives] == [1, 2, 3, 4, 5]
    starts = [parse_iso(alternative["start"]) for alternative in alternatives]
    assert all(start > FIXED_NOW for start in starts)
    assert all(start != planned_start for start in starts)
    assert starts == [
        FIXED_NOW + timedelta(hours=offset) for offset in (1, 3, 5, 7, 9)
    ]
    assert f"Found {len(alternatives)} future alternative window(s)" in data["explanation"]
    assert "Best alternative starts 16 Dec 12:30 IST and scores 0.00/100." in data["explanation"]


def test_recommendations_and_evaluation_without_forecast_never_invent_data(session_env):
    client, repo, _, _ = session_env
    repo.put_ground(make_ground("g2", ground_name="No Forecast Ground"))
    response = client.get("/practice-sessions/recommendations?ground_id=g2&duration_hours=2")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["available"] is False
    assert data["windows"] == []
    assert data["confidence"]["confidence_level"] == "unknown"
    assert data["missing_data"]
    assert "No stored forecast data" in data["missing_data"][0]
    assert data["stale_data"] == []

    created = _create_session(client, ground_id="g2")
    assert created.status_code == 201
    payload = created.json()["data"]
    evaluation = payload["evaluation"]
    assert evaluation["available"] is False
    assert evaluation["status"] == "unavailable"
    assert evaluation["score"] is None
    assert evaluation["missing_data"]
    assert "No score was invented" in evaluation["explanation"]
    assert "No stored forecast data" in payload["recommendations"]["missing_data"][0]
    assert payload["recommendations"]["windows"] == []


def test_evaluation_flags_missing_pollutants_and_stale_data(session_env):
    client, repo, ground, _ = session_env
    repo.put_forecast_series(
        make_series(
            ground,
            start=FIXED_NOW,
            hours=48,
            fetched_at=FIXED_NOW,
            pm2_5=lambda index: None if index in (2, 3) else 20.0,
        )
    )
    created = _create_session(client, start=FIXED_NOW + timedelta(hours=2), duration_hours=2)
    assert created.status_code == 201
    evaluation = created.json()["data"]["evaluation"]
    assert evaluation["available"] is True
    assert evaluation["status"] == "incomplete"
    assert evaluation["score"] is not None
    assert any("PM2.5" in item for item in evaluation["missing_data"])
    assert any("not replaced with zero" in item for item in evaluation["missing_data"])
    assert evaluation["stale_data"] == []
    assert evaluation["data_freshness"]["is_stale"] is False

    repo.put_forecast_series(
        make_series(
            ground,
            start=FIXED_NOW,
            hours=48,
            fetched_at=FIXED_NOW - timedelta(hours=7),
        )
    )
    stale = _create_session(client, start=FIXED_NOW + timedelta(hours=2), duration_hours=2)
    assert stale.status_code == 201
    stale_eval = stale.json()["data"]["evaluation"]
    assert stale_eval["available"] is True
    assert stale_eval["status"] == "stale"
    assert stale_eval["score"] is not None
    assert stale_eval["data_freshness"]["is_stale"] is True
    assert stale_eval["stale_data"]
    assert "stale" in stale_eval["stale_data"][0].lower()
    assert stale_eval["confidence"]["freshness"] if "freshness" in stale_eval["confidence"] else True
    assert stale_eval["confidence"]["factors"]["freshness"] == 0.0
    assert "stale" in stale_eval["explanation"].lower()


def test_evaluation_incomplete_slots_and_outside_horizon(session_env):
    client, repo, ground, _ = session_env
    repo.put_forecast_series(
        make_series(ground, start=FIXED_NOW, hours=2, fetched_at=FIXED_NOW)
    )
    incomplete = _create_session(
        client, start=FIXED_NOW + timedelta(hours=1), duration_hours=2
    )
    assert incomplete.status_code == 201
    evaluation = incomplete.json()["data"]["evaluation"]
    assert evaluation["available"] is False
    assert evaluation["status"] == "incomplete"
    assert evaluation["score"] is None
    assert any("Missing forecast slots" in item for item in evaluation["missing_data"])
    assert "Missing data was not filled in" in evaluation["explanation"]

    # Restore full forecast and plan beyond the 48-hour forecast horizon.
    repo.put_forecast_series(
        make_series(ground, start=FIXED_NOW, hours=48, fetched_at=FIXED_NOW)
    )
    outside = _create_session(
        client, start=FIXED_NOW + timedelta(hours=50), duration_hours=1
    )
    assert outside.status_code == 201
    outside_eval = outside.json()["data"]["evaluation"]
    assert outside_eval["available"] is False
    assert outside_eval["status"] == "outside_forecast_horizon"
    assert outside_eval["score"] is None
    assert any("outside" in item.lower() for item in outside_eval["missing_data"])
    assert "extrapolated" in outside_eval["explanation"].lower()


def test_session_list_get_and_empty_replan_history(session_env):
    client, _, _, _ = session_env
    first = _create_session(client)
    second = _create_session(client, duration_hours=3)
    first_id = first.json()["data"]["session"]["session_id"]
    second_id = second.json()["data"]["session"]["session_id"]

    listed = client.get("/practice-sessions")
    assert listed.status_code == 200
    data = listed.json()["data"]
    assert data["count"] == 2
    assert {item["session_id"] for item in data["sessions"]} == {first_id, second_id}
    _assert_no_owner_leak(listed.json())

    detail = client.get(f"/practice-sessions/{first_id}")
    assert detail.status_code == 200
    assert detail.json()["data"]["session_id"] == first_id
    _assert_no_owner_leak(detail.json())

    history = client.get(f"/practice-sessions/{first_id}/replan-history")
    assert history.status_code == 200
    history_data = history.json()["data"]
    assert history_data["count"] == 0
    assert history_data["history"] == []
    assert parse_iso(history_data["current_planned_start"]) == parse_iso(
        history_data["original_planned_start"]
    )

    missing = client.get("/practice-sessions/ps_0000000000000000")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "SESSION_NOT_FOUND"
    malformed = client.get("/practice-sessions/not-a-session-id")
    assert malformed.status_code == 422


def test_replan_evaluation_changed_forecast_and_confirmation_preserves_original(session_env):
    client, repo, ground, _ = session_env
    created = _create_session(client)
    assert created.status_code == 201
    created_data = created.json()["data"]
    session = created_data["session"]
    original_start = parse_iso(session["planned_start"])
    original_end = parse_iso(session["planned_end"])
    initial_score = created_data["evaluation"]["score"]
    session_id = session["session_id"]

    # Forecast changes materially: the original hours become very poor, later hours are better.
    def pm2_5(index: int) -> float:
        return 120.0 if index in (2, 3) else 5.0

    def pm10(index: int) -> float:
        return 250.0 if index in (2, 3) else 10.0

    def ozone(index: int) -> float:
        return 200.0 if index in (2, 3) else 10.0

    def no2(index: int) -> float:
        return 100.0 if index in (2, 3) else 5.0

    repo.put_forecast_series(
        make_series(
            ground,
            start=FIXED_NOW,
            hours=48,
            fetched_at=FIXED_NOW,
            pm2_5=pm2_5,
            pm10=pm10,
            ozone=ozone,
            nitrogen_dioxide=no2,
        )
    )

    evaluated = client.post(f"/practice-sessions/{session_id}/replan")
    assert evaluated.status_code == 200
    data = evaluated.json()["data"]
    assert data["session_id"] == session_id
    assert data["session_version"] == 1
    assert data["requires_confirmation"] is True
    assert data["available"] is True
    assert data["explanation"] and "not been changed" in data["explanation"]
    assert data["notes"] and any("explicitly confirm" in note for note in data["notes"])
    assert data["original_evaluation"]["score"] == 0.0
    assert data["original_evaluation"]["score"] != initial_score
    assert data["original_evaluation"]["status"] == "available"
    assert parse_iso(data["original_evaluation"]["start"]) == original_start
    assert parse_iso(data["original_evaluation"]["end"]) == original_end
    assert data["alternatives"]
    for alternative in data["alternatives"]:
        assert parse_iso(alternative["start"]) != original_start
        assert parse_iso(alternative["start"]) > FIXED_NOW
        assert parse_iso(alternative["end"]) - parse_iso(alternative["start"]) == timedelta(hours=2)
        assert parse_iso(alternative["end"]) - parse_iso(alternative["start"]) == (
            original_end - original_start
        )
        assert alternative["score"] > data["original_evaluation"]["score"]
        assert alternative["score_delta_vs_original"] is not None
        assert alternative["score_delta_vs_original"] > 0
        assert "versus the original" in alternative["comparison_summary"]
        assert alternative["data_freshness"]["available"] is True
        assert alternative["confidence"]["confidence_level"] in {
            "high",
            "medium",
            "low",
            "very_low",
        }
        assert alternative["explanation"]

    # Evaluation did not mutate the stored session.
    unchanged = client.get(f"/practice-sessions/{session_id}").json()["data"]
    assert unchanged["status"] == "planned"
    assert unchanged["version"] == 1
    assert parse_iso(unchanged["planned_start"]) == original_start
    assert unchanged["replan_history"] == []

    selected = data["alternatives"][0]
    selected_start = parse_iso(selected["start"])
    mismatch = client.post(
        f"/practice-sessions/{session_id}/replan/confirm",
        json={
            "expected_version": 1,
            "replacement_start": selected["start"],
            "alternative_window_id": "wrong-window-id",
        },
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["error"]["code"] == "INVALID_REPLAN_SELECTION"

    confirmed = client.post(
        f"/practice-sessions/{session_id}/replan/confirm",
        json={
            "expected_version": 1,
            "replacement_start": selected["start"],
            "alternative_window_id": selected["alternative_id"],
            "reason": "Forecast shifted; moving to a cleaner window.",
        },
    )
    assert confirmed.status_code == 200
    confirmed_data = confirmed.json()["data"]
    updated = confirmed_data["session"]
    decision = confirmed_data["decision"]
    assert updated["status"] == "replanned"
    assert updated["version"] == 2
    assert parse_iso(updated["planned_start"]) == selected_start
    assert parse_iso(updated["planned_end"]) == parse_iso(selected["end"])
    assert parse_iso(updated["original_planned_start"]) == original_start
    assert parse_iso(updated["original_planned_end"]) == original_end
    assert updated["replan_count"] == 1
    assert len(updated["replan_history"]) == 1
    assert updated["last_replanned_at"] is not None
    assert decision["sequence"] == 1
    assert decision["reason"] == "Forecast shifted; moving to a cleaner window."
    assert "versus the original" in decision["comparison_summary"]
    assert parse_iso(decision["original_window"]["start"]) == original_start
    assert parse_iso(decision["replacement_window"]["start"]) == selected_start
    assert decision["original_window"]["score"] == 0.0
    assert decision["replacement_window"]["score"] == selected["score"]
    assert decision["replacement_window"]["confidence"]["confidence_level"]
    assert decision["replacement_window"]["data_freshness"]["fetched_at"] is not None
    _assert_no_owner_leak(confirmed.json())

    history = client.get(f"/practice-sessions/{session_id}/replan-history").json()["data"]
    assert history["count"] == 1
    assert history["status"] == "replanned"
    assert history["version"] == 2
    assert parse_iso(history["original_planned_start"]) == original_start
    assert parse_iso(history["current_planned_start"]) == selected_start
    assert history["last_replanned_at"] is not None
    record = history["history"][0]
    assert record["reason"] == "Forecast shifted; moving to a cleaner window."
    assert parse_iso(record["decided_at"]) == FIXED_NOW

    listed = client.get("/practice-sessions").json()["data"]
    assert listed["count"] == 1
    assert listed["sessions"][0]["status"] == "replanned"


def test_confirm_replan_rejects_stale_version_and_duplicate_requests(session_env):
    client, _, _, _ = session_env
    created = _create_session(client)
    session_id = created.json()["data"]["session"]["session_id"]
    evaluation = client.post(f"/practice-sessions/{session_id}/replan").json()["data"]
    alternative = evaluation["alternatives"][0]

    wrong_version = client.post(
        f"/practice-sessions/{session_id}/replan/confirm",
        json={
            "expected_version": 99,
            "replacement_start": alternative["start"],
        },
    )
    assert wrong_version.status_code == 409
    assert wrong_version.json()["error"]["code"] == "SESSION_VERSION_CONFLICT"

    unavailable_start = client.post(
        f"/practice-sessions/{session_id}/replan/confirm",
        json={
            "expected_version": 1,
            "replacement_start": created.json()["data"]["session"]["planned_start"],
        },
    )
    assert unavailable_start.status_code == 409
    assert unavailable_start.json()["error"]["code"] == "REPLACEMENT_UNAVAILABLE"

    payload = {
        "expected_version": 1,
        "replacement_start": alternative["start"],
        "alternative_window_id": alternative["alternative_id"],
    }
    first = client.post(f"/practice-sessions/{session_id}/replan/confirm", json=payload)
    assert first.status_code == 200
    assert first.json()["data"]["session"]["version"] == 2
    assert first.json()["data"]["decision"]["reason"]

    duplicate = client.post(f"/practice-sessions/{session_id}/replan/confirm", json=payload)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "SESSION_VERSION_CONFLICT"

    detail = client.get(f"/practice-sessions/{session_id}").json()["data"]
    assert detail["version"] == 2
    assert detail["replan_count"] == 1
    assert len(detail["replan_history"]) == 1


def test_replan_reports_no_suitable_alternative(session_env):
    client, repo, _, _ = session_env
    repo.put_ground(make_ground("g2", ground_name="Dry Ground"))
    created = _create_session(client, ground_id="g2")
    session_id = created.json()["data"]["session"]["session_id"]
    evaluated = client.post(f"/practice-sessions/{session_id}/replan")
    assert evaluated.status_code == 200
    data = evaluated.json()["data"]
    assert data["available"] is False
    assert data["alternatives"] == []
    assert data["no_alternative_reason"]
    assert "No usable forecast data" in data["no_alternative_reason"]
    assert data["original_evaluation"]["status"] == "unavailable"
    assert "not been changed" in data["explanation"]
    assert data["requires_confirmation"] is True

    confirm = client.post(
        f"/practice-sessions/{session_id}/replan/confirm",
        json={
            "expected_version": 1,
            "replacement_start": (FIXED_NOW + timedelta(hours=5)).isoformat(),
        },
    )
    assert confirm.status_code == 409
    assert confirm.json()["error"]["code"] == "REPLACEMENT_UNAVAILABLE"


def test_replan_with_stale_forecast_is_explicitly_flagged(session_env):
    client, repo, ground, _ = session_env
    repo.put_forecast_series(
        make_series(
            ground,
            start=FIXED_NOW,
            hours=48,
            fetched_at=FIXED_NOW - timedelta(hours=7),
        )
    )
    created = _create_session(client)
    session_id = created.json()["data"]["session"]["session_id"]
    evaluated = client.post(f"/practice-sessions/{session_id}/replan").json()["data"]
    assert evaluated["data_freshness"]["is_stale"] is True
    assert evaluated["stale_data"]
    assert "stale" in evaluated["stale_data"][0].lower()
    assert evaluated["original_evaluation"]["status"] == "stale"
    assert evaluated["original_evaluation"]["stale_data"]
    for alternative in evaluated["alternatives"]:
        assert alternative["data_freshness"]["is_stale"] is True
        assert alternative["stale_data"]


# ------------------------------------------------------------------ auth / ownership
def _rsa_keypair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return private_pem, public_pem


def _make_token(private_pem, settings, *, sub: str, email: str = "user@example.com", groups=None):
    now = dt.datetime.now(dt.timezone.utc)
    claims = {
        "sub": sub,
        "cognito:groups": groups or ["user"],
        "iss": settings.cognito_issuer,
        "client_id": settings.cognito_app_client_id,
        "token_use": "access",
        "iat": now,
        "exp": now + dt.timedelta(minutes=5),
        "email": email,
    }
    return jwt.encode(claims, private_pem, algorithm="RS256")


@pytest.fixture
def auth_session_env():
    private_pem, public_pem = _rsa_keypair()
    settings = Settings(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=False,
        storage_backend="memory",
        log_level="CRITICAL",
        cognito_region="us-east-1",
        cognito_user_pool_id="test-pool",
        cognito_app_client_id="test-client",
    )
    repo = InMemoryRepository()
    container = build_container(settings, repository=repo, now_fn=lambda: FIXED_NOW)
    ground = make_ground("g1")
    repo.put_ground(ground)
    repo.put_forecast_series(
        make_series(ground, start=FIXED_NOW, hours=48, fetched_at=FIXED_NOW)
    )
    verifier = TokenVerifier(settings, static_public_key=public_pem)
    application = create_app(settings, container=container, token_verifier=verifier)
    application.state._test_private_pem = private_pem
    with TestClient(application) as client:
        yield client, repo, settings, private_pem


def test_session_endpoints_require_authentication_and_isolate_owners(auth_session_env):
    client, repo, settings, private_pem = auth_session_env
    body = {
        "ground_id": "g1",
        "planned_start": (FIXED_NOW + timedelta(hours=2)).isoformat(),
        "duration_hours": 2,
    }
    assert client.get("/practice-sessions").status_code == 401
    assert client.get("/practice-sessions/recommendations?ground_id=g1&duration_hours=2").status_code == 200

    user1 = _make_token(private_pem, settings, sub="user-1", email="one@example.com")
    user2 = _make_token(private_pem, settings, sub="user-2", email="two@example.com")
    headers1 = {"Authorization": f"Bearer {user1}"}
    headers2 = {"Authorization": f"Bearer {user2}"}

    unauthorized_create = client.post("/practice-sessions", json=body)
    assert unauthorized_create.status_code == 401
    assert unauthorized_create.json()["error"]["code"] == "UNAUTHENTICATED"

    created = client.post("/practice-sessions", json=body, headers=headers1)
    assert created.status_code == 201
    _assert_no_owner_leak(created.json())
    session_id = created.json()["data"]["session"]["session_id"]
    assert repo.get_practice_session("user-1", session_id) is not None
    assert repo.get_practice_session("user-2", session_id) is None

    # The second user cannot list, read, replan, confirm or view history for another owner's session.
    assert client.get("/practice-sessions", headers=headers2).json()["data"]["count"] == 0
    assert client.get(f"/practice-sessions/{session_id}", headers=headers2).status_code == 404
    assert client.post(f"/practice-sessions/{session_id}/replan", headers=headers2).status_code == 404
    assert (
        client.post(
            f"/practice-sessions/{session_id}/replan/confirm",
            headers=headers2,
            json={"expected_version": 1, "replacement_start": (FIXED_NOW + timedelta(hours=3)).isoformat()},
        ).status_code
        == 404
    )
    assert (
        client.get(f"/practice-sessions/{session_id}/replan-history", headers=headers2).status_code
        == 404
    )

    # The owner can read and the session remains unmodified after the other user's attempts.
    own = client.get(f"/practice-sessions/{session_id}", headers=headers1)
    assert own.status_code == 200
    assert own.json()["data"]["status"] == "planned"
    assert own.json()["data"]["version"] == 1
    assert client.get("/practice-sessions", headers=headers1).json()["data"]["count"] == 1

    # A request-body owner_sub cannot override verified identity.
    injected = client.post(
        "/practice-sessions",
        headers=headers1,
        json={**body, "owner_sub": "user-2"},
    )
    assert injected.status_code == 422


def test_session_endpoints_fail_closed_when_auth_provider_unavailable():
    class BrokenVerifier:
        def verify(self, token: str):
            raise AppError(
                "Authentication service is unavailable.",
                status_code=503,
                code="AUTH_PROVIDER_UNAVAILABLE",
            )

    settings = Settings(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=False,
        storage_backend="memory",
        log_level="CRITICAL",
        cognito_region="us-east-1",
        cognito_user_pool_id="test-pool",
        cognito_app_client_id="test-client",
    )
    application = create_app(settings, token_verifier=BrokenVerifier())
    with TestClient(application) as client:
        response = client.post(
            "/practice-sessions",
            headers={"Authorization": "Bearer any-token"},
            json={
                "ground_id": "g1",
                "planned_start": (FIXED_NOW + timedelta(hours=2)).isoformat(),
                "duration_hours": 2,
            },
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "AUTH_PROVIDER_UNAVAILABLE"


def test_service_create_session_rejects_naive_datetime_directly(session_env):
    _, repo, _, container = session_env
    with pytest.raises(ValueError):
        PracticeSessionCreate.model_validate(
            {
                "ground_id": "g1",
                "planned_start": "2026-12-16T08:00:00",
                "duration_hours": 2,
            }
        )
    assert repo.list_practice_sessions(LOCAL_OWNER_SUB) == []
    session = container.practice_session_service.create_session(
        PracticeSessionCreate(
            ground_id="g1",
            planned_start=FIXED_NOW + timedelta(hours=2),
            duration_hours=2,
            practice_type="general_practice",
        ),
        owner_sub="custom-owner",
    )
    assert session.session.practice_type == "general_practice"
    assert repo.get_practice_session("custom-owner", session.session.session_id) is not None
