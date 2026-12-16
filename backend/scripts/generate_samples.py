"""Regenerate docs/samples/*.json from the mock-mode app with a fixed clock."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.container import build_container  # noqa: E402
from app.main import create_app  # noqa: E402

FIXED_NOW = datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc)


def main() -> int:
    settings = Settings(_env_file=None, mock_mode=True, auto_seed_mock=True, storage_backend="memory")

    def fixed_now() -> datetime:
        return FIXED_NOW

    container = build_container(settings, now_fn=fixed_now)
    container.seed_mock_if_needed()
    app = create_app(settings, container)

    out_dir = PROJECT_ROOT / "docs" / "samples"
    out_dir.mkdir(parents=True, exist_ok=True)

    def dump(name: str, payload: object) -> None:
        (out_dir / name).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    with TestClient(app) as client:
        ground_request = {
            "ground_id": "sample-ground-blr-4",
            "ground_name": "Sample Turf Ground 4 (Demo)",
            "city": "Bengaluru",
            "latitude": 12.9760,
            "longitude": 77.6000,
            "address": "Demo address - not a real venue",
            "nearest_monitoring_station_id": None,
        }
        dump("ground-create-request.json", ground_request)
        response = client.post("/grounds", json=ground_request)
        response.raise_for_status()
        dump("ground-create-response.json", response.json())

        response = client.get(
            "/grounds/compare",
            params={"ground_ids": "sample-ground-blr-1,sample-ground-blr-2,sample-ground-blr-3"},
        )
        response.raise_for_status()
        dump("compare-response.json", response.json())

        response = client.get("/air-quality/sample-ground-blr-1")
        response.raise_for_status()
        dump("air-quality-response.json", response.json())

        response = client.get("/practice-windows/sample-ground-blr-1")
        response.raise_for_status()
        dump("practice-windows-response.json", response.json())

        response = client.get("/recommendations", params={"city": "Bengaluru"})
        response.raise_for_status()
        dump("recommendations-response.json", response.json())

        subscribe_request = {
            "ground_id": "sample-ground-blr-1",
            "email": "fan@example.com",
            "score_change_threshold": 10,
        }
        dump("subscribe-request.json", subscribe_request)
        response = client.post("/notifications/subscribe", json=subscribe_request)
        response.raise_for_status()
        dump("subscribe-response.json", response.json())

        response = client.get("/grounds/does-not-exist")
        dump("error-response.json", response.json())

    print(f"Wrote samples to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
