"""Lambda handler for the API Lambda (API Gateway HTTP API / REST proxy -> FastAPI via Mangum)."""

from __future__ import annotations

from mangum import Mangum

from app.main import app

handler = Mangum(app, lifespan="off")
