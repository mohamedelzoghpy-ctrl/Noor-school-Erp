from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "School ERP API"
    app_version: str = "0.1.0"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://school_erp:school_erp@localhost:5433/school_erp"
    cors_origins: str = "http://localhost:5173,http://localhost:5174,http://localhost:8080"

    jwt_secret: str = "dev-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30
    refresh_token_days: int = 7
    password_iterations: int = 600_000

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "school-erp@example.com"
    smtp_use_tls: bool = True
    upload_dir: str = "uploads"

    redis_url: str = "redis://localhost:6379/0"

    payment_provider: str = "mock"
    payment_api_key: str = ""
    payment_webhook_secret: str = ""
    payment_return_url: str = "http://localhost:5174/portal?payment=done"

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
