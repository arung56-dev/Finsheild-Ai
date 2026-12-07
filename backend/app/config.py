import secrets
from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_LEGACY_DEFAULT_SECRET = "finshield-dev-local-secret-change-in-production-9f8e7d6c5b4a"


class Settings(BaseSettings):
    app_name: str = "FinShield AI"
    app_version: str = "1.0.0"
    environment: str = "production"
    database_url: str = "sqlite:///./finshield.db"
    secret_key: str = Field(default="", validation_alias="FINSHIELD_SECRET_KEY")
    enable_demo_login: bool = Field(default=False, validation_alias="ENABLE_DEMO_LOGIN")
    seed_demo_users: bool = Field(default=False, validation_alias="SEED_DEMO_USERS")
    rate_limit_backend: str = Field(default="memory", validation_alias="RATE_LIMIT_BACKEND")
    redis_url: str = Field(default="", validation_alias="REDIS_URL")
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 480
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,http://localhost:4173"
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @model_validator(mode="after")
    def _validate_secret_key(self) -> "Settings":
        env = self.environment.strip().lower()
        key = (self.secret_key or "").strip()
        if env != "development":
            if not key or len(key) < 32 or key == _LEGACY_DEFAULT_SECRET:
                raise ValueError(
                    "FINSHIELD_SECRET_KEY must be set to a strong non-default secret (>= 32 characters) in non-development environments."
                )
        elif not key:
            # Generate an ephemeral per-process dev key rather than hardcoding a static secret in source
            self.secret_key = secrets.token_urlsafe(48)
        return self

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def demo_features_enabled(self) -> bool:
        return self.environment.strip().lower() == "development" and bool(self.enable_demo_login)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
