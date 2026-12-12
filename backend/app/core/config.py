from functools import lru_cache
from re import fullmatch
from typing import Literal
from urllib.parse import urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_BRAND = "Orchest ERP"
DEMO_ACCOUNT_EMAILS = tuple(
    f"{role}@supplychainos.dev" for role in ("admin", "procurement", "warehouse", "viewer")
)


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    APP_NAME: str = APP_BRAND
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: Literal["development", "demo", "public-demo", "company"] = "development"

    DATABASE_URL: str = (
        "postgresql+asyncpg://erp_user:erp_dev_password@localhost:5432/supplychain_erp"
    )
    REDIS_URL: str = "redis://localhost:6379/0"

    SECRET_KEY: str = "dev-secret-key-change-in-production-use-32-bytes"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ]

    @property
    def is_company(self) -> bool:
        return self.ENVIRONMENT == "company"

    @property
    def is_public_demo(self) -> bool:
        return self.ENVIRONMENT == "public-demo"

    @property
    def is_hosted(self) -> bool:
        return self.is_company or self.is_public_demo

    @model_validator(mode="after")
    def validate_hosted(self) -> "Settings":
        if not self.is_hosted:
            return self
        database = urlsplit(self.DATABASE_URL)
        redis = urlsplit(self.REDIS_URL)
        if database.scheme != "postgresql+asyncpg" or not database.hostname:
            raise ValueError("Hosted modes require an explicit PostgreSQL URL")
        if redis.scheme not in {"redis", "rediss"} or not redis.hostname:
            raise ValueError("Hosted modes require an explicit Redis URL")
        secrets = [self.SECRET_KEY, database.password or "", redis.password or ""]
        if not all(fullmatch(r"[0-9a-fA-F]{64}", secret) for secret in secrets):
            raise ValueError(
                "Hosted signing, database, and Redis secrets must be 64 hex characters"
            )
        if len({secret.lower() for secret in secrets}) != len(secrets):
            raise ValueError("Hosted signing, database, and Redis secrets must be distinct")
        if "*" in self.CORS_ORIGINS:
            raise ValueError("Hosted modes require explicit origins or same-origin requests")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
