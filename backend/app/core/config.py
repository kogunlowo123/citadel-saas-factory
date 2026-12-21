"""Application configuration via environment variables."""

import secrets
from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings

# Environments in which an unset signing secret is replaced by a random one
# generated for the lifetime of the process. Anywhere else the secret must be
# supplied, because a per-process value differs between workers and restarts.
_EPHEMERAL_SECRET_ENVS = frozenset({"development", "test"})


def _ephemeral_secret() -> str:
    return secrets.token_urlsafe(48)


class Settings(BaseSettings):
    """Central configuration loaded from environment variables / .env file."""

    app_name: str = "Citadel SaaS Factory"
    app_env: str = "development"
    debug: bool = False
    secret_key: str = Field(default_factory=_ephemeral_secret)

    # Database
    database_url: str = "postgresql+asyncpg://citadel:citadel@localhost:5432/citadel"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Auth
    jwt_secret: str = Field(default_factory=_ephemeral_secret)
    jwt_algorithm: str = "HS256"
    jwt_access_expire_minutes: int = 30
    jwt_refresh_expire_minutes: int = 10080  # 7 days

    # Stripe
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""

    # CORS
    cors_origins: list[str] = ["http://localhost:3000"]

    model_config = {"env_file": ".env", "extra": "ignore"}

    @model_validator(mode="after")
    def _require_explicit_secrets(self) -> Self:
        """Refuse to start outside development without explicitly configured secrets."""
        if self.app_env in _EPHEMERAL_SECRET_ENVS:
            return self
        missing = sorted({"secret_key", "jwt_secret"} - self.model_fields_set)
        if missing:
            names = ", ".join(name.upper() for name in missing)
            raise ValueError(f"{names} must be set when APP_ENV={self.app_env!r}")
        return self


settings = Settings()
