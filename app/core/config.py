import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Eye Alignment Check API"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    secret_key: str = "development-only-change-this-secret-key"
    database_url: str = "sqlite+aiosqlite:///./strabismus.db"
    redis_url: str | None = None
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    password_reset_minutes: int = 20
    allowed_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]
    upload_dir: Path = Path("uploads")
    max_upload_bytes: int = 8 * 1024 * 1024
    screening_upload_enabled: bool = False
    screening_image_ttl_minutes: int = 15
    frontend_reset_url: str = "http://localhost:3000/reset-password"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str = "no-reply@example.com"
    smtp_use_tls: bool = True

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_origins(cls, value: object) -> object:
        if isinstance(value, str):
            if value.lstrip().startswith("["):
                parsed = json.loads(value)
                if not isinstance(parsed, list):
                    raise ValueError("ALLOWED_ORIGINS JSON value must be an array")
                return parsed
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def validate_production_safety(self) -> "Settings":
        if self.is_production:
            if self.secret_key.startswith("development-") or len(self.secret_key) < 32:
                raise ValueError("Production SECRET_KEY must be a random value of at least 32 characters")
            if self.database_url.startswith("sqlite"):
                raise ValueError("Production DATABASE_URL must use PostgreSQL")
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
