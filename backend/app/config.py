"""Application configuration loaded from environment variables."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime settings.

    Defaults are local-safe: mock mode on, in-memory storage, no AWS calls.
    Lambda overrides these values with environment variables in template.yaml.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "clear-air-window"
    app_version: str = "1.0.0"
    app_env: str = "local"
    # "local" keeps the local-development auth bypass. The SAM template sets
    # "aws" for every deployed stage so missing auth config fails closed.
    deployment_target: Literal["local", "aws"] = "local"
    log_level: str = "INFO"
    # Local development keeps interactive docs. Deployed stages pass ENABLE_API_DOCS=false.
    enable_api_docs: bool | None = None
    cors_origins: str = "http://localhost:3000,http://localhost:5173,http://127.0.0.1:5173,http://127.0.0.1:8000"
    # Cognito User Pool authentication. When both values are set, JWT bearer
    # tokens are required on protected endpoints.
    cognito_region: str = "ap-south-1"
    cognito_user_pool_id: str | None = None
    cognito_app_client_id: str | None = None
    # Local / mock mode. Mock data is always marked as synthetic.
    mock_mode: bool = True
    auto_seed_mock: bool = True
    storage_backend: Literal["memory", "dynamodb"] = "memory"

    # AWS
    aws_region: str = "ap-south-1"
    dynamodb_endpoint_url: str | None = None
    grounds_table: str = "clear-air-window-grounds"
    observations_table: str = "clear-air-window-observations"
    forecasts_table: str = "clear-air-window-forecasts"
    recommendations_table: str = "clear-air-window-recommendations"
    notifications_table: str = "clear-air-window-notification-preferences"
    sns_topic_arn: str | None = None

    # Notifications
    notification_score_change_threshold: float = Field(default=10.0, ge=0.0, le=100.0)
    notification_cooldown_minutes: int = Field(default=180, ge=0)

    # Ingestion runtime budget (keeps a run below the Lambda timeout).
    ingestion_time_budget_seconds: float = Field(default=100.0, gt=0)

    # Open-Meteo forecast provider
    open_meteo_base_url: str = "https://air-quality-api.open-meteo.com/v1/air-quality"
    # Separate regional weather forecast endpoint. The Air Quality API does not
    # expose weather variables; weather stays optional on the same series.
    open_meteo_weather_base_url: str = "https://api.open-meteo.com/v1/forecast"
    open_meteo_timeout_seconds: float = Field(default=10.0, gt=0)
    http_max_attempts: int = Field(default=3, ge=1, le=8)
    http_backoff_base_seconds: float = Field(default=0.5, ge=0)
    http_backoff_max_seconds: float = Field(default=8.0, ge=0)
    # Optional jitter added to HTTP retry delays. Zero keeps deterministic delays.
    http_backoff_jitter_seconds: float = Field(default=0.0, ge=0, le=8.0)
    forecast_hours: int = Field(default=48, ge=6, le=48)
    forecast_ttl_hours: int = Field(default=168, ge=1)
    # Dated forecast-run snapshots are kept for evaluation/backtesting. They share
    # the forecasts table and its TTL attribute, but use a longer retention window.
    forecast_snapshot_retention_days: int = Field(default=30, ge=1, le=365)
    forecast_stale_after_minutes: int = Field(default=360, ge=1)
    observed_stale_after_minutes: int = Field(default=360, ge=1)
    default_timezone: str = "Asia/Kolkata"

    # CPCB / OGD observed AQI provider. Disabled until a valid API key is set.
    cpcb_enabled: bool = False
    cpcb_base_url: str = "https://api.data.gov.in/resource"
    cpcb_resource_id: str = "3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
    # Secret source: env (default local), secretsmanager or ssm (recommended in AWS).
    cpcb_secret_provider: Literal["env", "secretsmanager", "ssm"] = "env"
    cpcb_api_key_secret_name: str | None = None
    cpcb_api_key: SecretStr | None = None
    cpcb_limit: int = Field(default=100, ge=1, le=1000)
    cpcb_max_pages: int = Field(default=10, ge=1, le=100)
    cpcb_timeout_seconds: float = Field(default=15.0, gt=0)

    # External cricket-facility discovery via OpenStreetMap Overpass API.
    # "none" disables external discovery explicitly; "overpass" is the primary
    # provider. Maximum search radius is fixed at 50 km in the discovery service.
    places_provider: Literal["none", "overpass"] = "overpass"
    overpass_base_url: str = "https://overpass-api.de/api/interpreter"
    # Optional configurable second endpoint for failover when the primary fails.
    overpass_fallback_base_url: str | None = None
    overpass_timeout_seconds: float = Field(default=120.0, gt=0)
    # Temporary cooldown after repeated Overpass failures. This is fail-closed:
    # during cooldown the provider reports unavailable instead of sending traffic.
    overpass_failure_threshold: int = Field(default=3, ge=1, le=20)
    overpass_cooldown_seconds: float = Field(default=30.0, ge=0, le=600)
    places_cache_ttl_seconds: float = Field(default=300.0, ge=0)
    places_max_results: int = Field(default=40, ge=1, le=100)
    places_report_max_length: int = Field(default=1000, ge=1, le=5000)

    # Ground comparison weights (product-design weights, not health thresholds).
    weight_observed: float = Field(default=0.40, ge=0)
    weight_forecast: float = Field(default=0.30, ge=0)
    weight_freshness: float = Field(default=0.15, ge=0)
    weight_station: float = Field(default=0.15, ge=0)
    proximity_radius_km: float = Field(default=25.0, gt=0)

    # Confidence factor weights. These are separate from ranking weights.
    confidence_weight_source: float = Field(default=0.20, ge=0)
    confidence_weight_freshness: float = Field(default=0.25, ge=0)
    confidence_weight_proximity: float = Field(default=0.15, ge=0)
    confidence_weight_coverage: float = Field(default=0.25, ge=0)
    confidence_weight_missing: float = Field(default=0.15, ge=0)

    # Practice windows
    default_practice_horizon_hours: int = Field(default=24, ge=6, le=48)
    max_practice_horizon_hours: int = Field(default=48, ge=6, le=48)
    default_window_hours: int = Field(default=3, ge=1, le=6)
    default_window_limit: int = Field(default=5, ge=1, le=10)

    # Practice session planning
    practice_session_max_days_ahead: int = Field(default=14, ge=1, le=90)

    # Limits and cache
    max_compare_grounds: int = Field(default=10, ge=2, le=20)
    recommendation_ttl_hours: int = Field(default=24, ge=1)

    @model_validator(mode="after")
    def _validate_cross_fields(self) -> Self:
        if self.weight_observed + self.weight_forecast + self.weight_freshness + self.weight_station <= 0:
            raise ValueError("At least one comparison weight must be positive.")
        if (
            self.confidence_weight_source
            + self.confidence_weight_freshness
            + self.confidence_weight_proximity
            + self.confidence_weight_coverage
            + self.confidence_weight_missing
            <= 0
        ):
            raise ValueError("At least one confidence weight must be positive.")
        if self.default_practice_horizon_hours > self.max_practice_horizon_hours:
            raise ValueError("default_practice_horizon_hours must not exceed max_practice_horizon_hours.")

        pool_id = (self.cognito_user_pool_id or "").strip()
        client_id = (self.cognito_app_client_id or "").strip()
        if bool(pool_id) != bool(client_id):
            raise ValueError(
                "cognito_user_pool_id and cognito_app_client_id must be set together."
            )
        if pool_id or client_id:
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", pool_id):
                raise ValueError("cognito_user_pool_id has an invalid format.")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", client_id):
                raise ValueError("cognito_app_client_id has an invalid format.")
            if not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-\d+", self.cognito_region.strip()):
                raise ValueError("cognito_region has an invalid format.")

        if self.deployed:
            if not (pool_id and client_id):
                raise ValueError(
                    "Cognito authentication configuration is required in deployed environments."
                )
            origins = self.cors_origin_list
            if not origins:
                raise ValueError("CORS origins must be explicitly configured in deployed environments.")
            if any("*" in origin for origin in origins):
                raise ValueError("Wildcard CORS origins are not allowed in deployed environments.")
            # Production must never silently serve synthetic forecasts, observations,
            # or auto-seeded sample grounds. Fail startup closed if env is missing.
            if self.mock_mode:
                raise ValueError("MOCK_MODE must be false in deployed environments.")
            if self.auto_seed_mock:
                raise ValueError("AUTO_SEED_MOCK must be false in deployed environments.")
        return self

    @property
    def deployed(self) -> bool:
        """True for AWS deployments and for non-local application environments."""
        local_envs = {"local", "dev", "development", "test"}
        return self.deployment_target == "aws" or self.app_env.strip().lower() not in local_envs

    @property
    def weights(self) -> dict[str, float]:
        return {
            "observed": self.weight_observed,
            "forecast": self.weight_forecast,
            "freshness": self.weight_freshness,
            "station_proximity": self.weight_station,
        }

    @property
    def confidence_weights(self) -> dict[str, float]:
        return {
            "source": self.confidence_weight_source,
            "freshness": self.confidence_weight_freshness,
            "station_proximity": self.confidence_weight_proximity,
            "forecast_coverage": self.confidence_weight_coverage,
            "missing_data": self.confidence_weight_missing,
        }

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def cognito_issuer(self) -> str | None:
        if not self.cognito_user_pool_id:
            return None
        return f"https://cognito-idp.{self.cognito_region}.amazonaws.com/{self.cognito_user_pool_id}"

    @property
    def cognito_jwks_url(self) -> str | None:
        issuer = self.cognito_issuer
        return f"{issuer}/.well-known/jwks.json" if issuer else None

    @property
    def auth_enabled(self) -> bool:
        return bool(self.cognito_issuer and self.cognito_app_client_id)

    @property
    def api_docs_enabled(self) -> bool:
        if self.enable_api_docs is not None:
            return self.enable_api_docs
        if self.deployed:
            return False
        return self.app_env.strip().lower() in {"local", "dev", "development", "test"}

    @property
    def cpcb_api_key_value(self) -> str | None:
        if self.cpcb_api_key is None:
            return None
        value = self.cpcb_api_key.get_secret_value().strip()
        return value or None

    @property
    def cpcb_secret_name_value(self) -> str | None:
        value = (self.cpcb_api_key_secret_name or "").strip()
        return value or None

    @property
    def cpcb_credentials_configured(self) -> bool:
        """True when the observed provider is enabled and has a key or secret source configured."""
        if not self.cpcb_enabled:
            return False
        if self.cpcb_secret_provider == "env":
            return bool(self.cpcb_api_key_value)
        return bool(self.cpcb_secret_name_value)

    @property
    def overpass_fallback_url_value(self) -> str | None:
        value = (self.overpass_fallback_base_url or "").strip()
        return value or None

    @property
    def places_credentials_configured(self) -> bool:
        """True only when the selected places provider is fully configured."""
        if self.places_provider == "overpass":
            return bool((self.overpass_base_url or "").strip())
        return False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
