"""Seed demo grounds from a JSON file into the configured repository.

Usage (from the project root):
    python scripts/seed_grounds.py                  # seed into current config
    python scripts/seed_grounds.py --ingest         # seed, then run ingestion
    python scripts/seed_grounds.py --file my.json   # use another seed file

For a live deployment, set STORAGE_BACKEND=dynamodb, MOCK_MODE=false and the
AWS credentials/region (or run the script inside an environment that has them).
With STORAGE_BACKEND=memory the script only fills an in-process repository, so
nothing is persisted after the script exits.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import get_settings  # noqa: E402
from app.container import build_container  # noqa: E402
from app.errors import AppError  # noqa: E402


# CloudFormation output keys -> Settings field names.
STACK_OUTPUT_TO_SETTING = {
    "GroundsTableName": "grounds_table",
    "ForecastsTableName": "forecasts_table",
    "ObservationsTableName": "observations_table",
    "RecommendationsTableName": "recommendations_table",
    "NotificationPreferencesTableName": "notifications_table",
    "AlertsTopicArn": "sns_topic_arn",
}


def apply_stack_outputs(settings: Any, outputs: dict[str, str]) -> Any:
    """Apply CloudFormation stack outputs to a Settings instance.

    Only known output keys are applied; unknown outputs are ignored. Returns the
    same settings object for convenience.
    """
    for output_key, setting_name in STACK_OUTPUT_TO_SETTING.items():
        value = outputs.get(output_key)
        if value is not None and value != "":
            setattr(settings, setting_name, value)
    return settings


def is_demo_seed(data: dict[str, Any], path: Path) -> bool:
    """Detect demo/synthetic markers so example grounds never enter a live registry."""
    if "grounds.seed.json" in path.name:
        return True
    for item in data.get("grounds", []) or []:
        if not isinstance(item, dict):
            continue
        for key in ("ground_name", "address", "ground_id"):
            value = str(item.get(key) or "")
            if "demo" in value.lower() or "sample turf" in value.lower():
                return True
    return False


def _read_stack_outputs(stack_name: str, region: str | None = None) -> dict[str, str]:
    import boto3

    client = boto3.client("cloudformation", region_name=region)
    response = client.describe_stacks(StackName=stack_name)
    stacks = response.get("Stacks") or []
    if not stacks:
        raise RuntimeError(f"CloudFormation stack '{stack_name}' was not found.")
    outputs = {}
    for item in stacks[0].get("Outputs", []) or []:
        key = item.get("OutputKey")
        value = item.get("OutputValue")
        if key is not None and value is not None:
            outputs[key] = value
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed demo grounds into the configured repository.")
    parser.add_argument(
        "--file",
        default=str(Path(__file__).with_name("grounds.seed.json")),
        help="Path to the seed JSON file (default: scripts/grounds.seed.json).",
    )
    parser.add_argument(
        "--ingest",
        action="store_true",
        help="Run ingestion for all grounds after seeding.",
    )
    parser.add_argument(
        "--stack-name",
        default=None,
        help="CloudFormation stack name. Table and topic names are read from its outputs.",
    )
    parser.add_argument(
        "--allow-demo",
        action="store_true",
        help="Explicitly allow a seed file marked as demo data (local development only).",
    )
    args = parser.parse_args()

    seed_path = Path(args.file)
    data = json.loads(seed_path.read_text(encoding="utf-8"))
    grounds = data.get("grounds", [])
    if not isinstance(grounds, list):
        print(json.dumps({"error": "Seed file must contain a 'grounds' list."}))
        return 2

    settings = get_settings()
    if settings.deployed and is_demo_seed(data, seed_path) and not args.allow_demo:
        print(
            json.dumps(
                {
                    "error": (
                        "Refusing to seed demo-marked grounds in a deployed environment. "
                        "Use a curated real-ground file or pass --allow-demo only for local development."
                    )
                }
            )
        )
        return 2
    if args.stack_name:
        outputs = _read_stack_outputs(args.stack_name, settings.aws_region)
        apply_stack_outputs(settings, outputs)
    container = build_container(settings)

    created: list[str] = []
    skipped: list[str] = []
    errors: list[dict[str, Any]] = []

    for payload in grounds:
        ground_id = payload.get("ground_id") if isinstance(payload, dict) else None
        try:
            if isinstance(ground_id, str) and container.repository.get_ground(ground_id) is not None:
                skipped.append(ground_id)
                continue
            ground = container.ground_service.add_ground(payload)
            created.append(ground.ground_id)
        except AppError as exc:
            errors.append({"ground_id": ground_id, "error": exc.message, "code": exc.code})
        except Exception as exc:  # noqa: BLE001 - report per-ground failures and continue
            errors.append({"ground_id": ground_id, "error": f"{type(exc).__name__}: {exc}"})

    summary: dict[str, Any] = {
        "seed_file": str(seed_path),
        "storage_backend": settings.storage_backend,
        "mock_mode": settings.mock_mode,
        "created": created,
        "skipped_existing": skipped,
        "errors": errors,
    }
    if settings.storage_backend == "memory":
        summary["warning"] = (
            "STORAGE_BACKEND=memory was used. Changes exist only in this process and are not persisted. "
            "Set STORAGE_BACKEND=dynamodb for a real deployment."
        )

    if args.ingest:
        try:
            summary["ingestion"] = container.ingestion_service.run()
        except Exception as exc:  # noqa: BLE001 - report the failure in the summary
            summary["ingestion_error"] = f"{type(exc).__name__}: {exc}"
            errors.append({"scope": "ingestion", "error": summary["ingestion_error"]})

    print(json.dumps(summary, indent=2, default=str))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
