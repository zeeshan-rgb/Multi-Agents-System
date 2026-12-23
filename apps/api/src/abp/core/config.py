from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ABP_", env_file=API_DIR / ".env", extra="ignore")

    environment: Literal["development", "production"] = "development"
    # Three separate logins: tenant data, accounts, and schema changes.
    app_database_url: SecretStr
    auth_database_url: SecretStr
    migration_database_url: SecretStr
    # Master keys for stored credentials. Kept outside the repository and the database.
    secret_keys_file: Path
    web_origin: str = "http://localhost:3410"
    mail_dir: Path = API_DIR / "var" / "mail"
    session_days: int = 14
    link_minutes: int = 60
    invitation_days: int = 7

    @model_validator(mode="after")
    def production_needs_https(self) -> Self:
        if self.environment == "production" and not self.web_origin.startswith("https://"):
            raise ValueError("ABP_WEB_ORIGIN must use https in production")
        return self

    @property
    def secure_cookies(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]
