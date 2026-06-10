from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_WEAK_SECRETS = {
    "change-me-to-a-long-random-secret-in-production",
    "secret",
    "changeme",
    "your-secret-key",
    "",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Application
    APP_NAME: str = "Ride Tracker"
    APP_VERSION: str = "2.0.0"
    DEBUG: bool = False

    # PostgreSQL — psycopg (v3) async driver
    DATABASE_URL: str = "postgresql+psycopg://trackiq:trackiq@localhost:5432/trackiq"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # JWT
    SECRET_KEY: str = "change-me-to-a-long-random-secret-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # fallback; roles use _ROLE_EXPIRY in security.py
    SA_TOKEN_EXPIRE_MINUTES: int = 240        # Super Admin: 4h
    ADMIN_TOKEN_EXPIRE_MINUTES: int = 1440    # School Admin: 24h
    DRIVER_PARENT_TOKEN_EXPIRE_MINUTES: int = 10080  # Driver/Parent: 7d

    # Location-update filtering
    MAX_ACCURACY_METERS: float = 20.0
    MIN_MOVEMENT_METERS: float = 10.0
    FORCE_UPDATE_SECONDS: int = 5

    # GPS polling intervals (seconds)
    GPS_INTERVAL_FOREGROUND: int = 5
    GPS_INTERVAL_BACKGROUND: int = 15

    # CORS — explicit allow-listed origins for production.
    # Regex is anchored (^ and $) to prevent substring bypass like http://localhost.evil.com.
    CORS_ORIGINS: list[str] = []
    CORS_ORIGIN_REGEX: str = r"^http://localhost:\d+$"

    # Notifications
    FIREBASE_CREDENTIALS_JSON: str = ""  # path to service account JSON; empty = FCM disabled

    @field_validator("SECRET_KEY")
    @classmethod
    def secret_key_must_be_strong(cls, v: str) -> str:
        if v.lower() in _WEAK_SECRETS or len(v) < 32:
            raise ValueError(
                "SECRET_KEY is weak or default — refusing to start. "
                "Set a strong key: python -c \"import secrets; print(secrets.token_hex(32))\""
            )
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
