"""Application settings loaded from environment / .env.

Every variable is documented in ``.env.example`` at the repository root.
Secrets are typed as :class:`SecretStr` so they never leak into logs or reprs.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class BotMode(StrEnum):
    POLLING = "polling"
    WEBHOOK = "webhook"


class PaymentMode(StrEnum):
    DEMO = "demo"
    LIVE = "live"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env",),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- general ---
    environment: Environment = Environment.DEVELOPMENT
    log_level: str = "INFO"
    log_json: bool | None = None  # default: JSON in production, console otherwise

    # --- telegram ---
    bot_token: SecretStr
    super_admin_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)
    bot_mode: BotMode = BotMode.POLLING
    public_base_url: str = "http://localhost:5173"
    webhook_path_secret: SecretStr = SecretStr("change-me")
    webhook_secret_token: SecretStr = SecretStr("change-me")
    miniapp_enabled: bool = True  # show Mini App buttons (needs the webapp deployed)
    bot_host: str = "127.0.0.1"
    bot_port: int = 8031

    # --- api ---
    api_host: str = "127.0.0.1"
    api_port: int = 8030
    init_data_ttl_seconds: int = 24 * 60 * 60
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # --- storage ---
    database_url: SecretStr
    redis_url: SecretStr = SecretStr("redis://127.0.0.1:6379/0")
    db_pool_size: int = 5
    db_max_overflow: int = 5
    media_dir: Path = Path("/var/lib/pro-service/media")
    backup_dir: Path = Path("/var/lib/pro-service/backups")
    backup_keep_days: int = 14

    # --- business ---
    stock_encryption_key: SecretStr
    default_language: str = "uz"
    payment_mode: PaymentMode = PaymentMode.DEMO

    # --- payment providers (Stage 2) ---
    payme_merchant_id: str | None = None
    payme_secret_key: SecretStr | None = None
    payme_test: bool = True
    click_service_id: str | None = None
    click_merchant_id: str | None = None
    click_merchant_user_id: str | None = None
    click_secret_key: SecretStr | None = None

    @field_validator("super_admin_ids", mode="before")
    @classmethod
    def _parse_ids(cls, value: object) -> object:
        if isinstance(value, str):
            return [int(part) for part in value.replace(";", ",").split(",") if part.strip()]
        if isinstance(value, int):
            return [value]
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @field_validator("public_base_url")
    @classmethod
    def _strip_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION

    @property
    def use_json_logs(self) -> bool:
        return self.is_production if self.log_json is None else self.log_json

    @property
    def webhook_path(self) -> str:
        return f"/tg-{self.webhook_path_secret.get_secret_value()}"

    @property
    def webhook_url(self) -> str:
        return f"{self.public_base_url}{self.webhook_path}"

    @property
    def webapp_url(self) -> str:
        return self.public_base_url

    @property
    def bot_id(self) -> int:
        return int(self.bot_token.get_secret_value().split(":", 1)[0])


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # values come from the environment
