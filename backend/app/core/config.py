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

    # Browser sessions: HttpOnly cookies + double-submit CSRF cookie.
    cookie_auth_enabled: bool = True
    access_cookie_name: str = "school_erp_access"
    refresh_cookie_name: str = "school_erp_refresh"
    csrf_cookie_name: str = "school_erp_csrf"
    csrf_header_name: str = "X-CSRF-Token"

    # Comma-separated IPs/CIDRs of reverse proxies whose X-Forwarded-For is trusted.
    # Empty means: never trust forwarded headers (use the TCP peer address).
    trusted_proxies: str = ""

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "school-erp@example.com"
    smtp_use_tls: bool = True
    upload_dir: str = "uploads"
    upload_max_bytes: int = 10 * 1024 * 1024
    upload_allowed_extensions: str = (
        ".pdf,.png,.jpg,.jpeg,.gif,.webp,.doc,.docx,.xls,.xlsx,.csv,.txt"
    )

    # Bulk student import limits (CSV/XLSX).
    import_max_bytes: int = 5 * 1024 * 1024
    import_max_rows: int = 5000

    # Report guards: max date range for attendance reports and max rows for
    # in-memory Excel/PDF exports (CSV exports stream and are capped higher).
    report_max_range_days: int = 366
    export_max_rows: int = 50000

    redis_url: str = "redis://localhost:6379/0"

    payment_provider: str = "mock"
    payment_api_key: str = ""
    payment_webhook_secret: str = ""
    payment_currency: str = "EGP"

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def cookie_secure(self) -> bool:
        """Secure cookies in production; plain HTTP works in development."""
        return (self.environment or "").strip().lower() == "production"


def validate_runtime_settings(settings: Settings) -> None:
    """Fail fast on unsafe production configuration (called at startup)."""
    if settings.environment != "production":
        return
    weak_secrets = {
        "",
        "dev-insecure-secret-change-me",
        "change-me-long-random-secret",
        "test-secret-key",
    }
    if settings.jwt_secret in weak_secrets or len(settings.jwt_secret) < 32:
        raise RuntimeError(
            "JWT_SECRET must be a strong secret (at least 32 characters) in production"
        )
    if "*" in settings.cors_origin_list:
        raise RuntimeError("CORS_ORIGINS must list explicit origins in production")
    provider = (settings.payment_provider or "").strip().lower()
    if provider in ("", "mock"):
        raise RuntimeError("PAYMENT_PROVIDER=mock is not allowed in production")
    if not (settings.payment_webhook_secret or "").strip():
        raise RuntimeError("PAYMENT_WEBHOOK_SECRET must be set in production")


@lru_cache
def get_settings() -> Settings:
    return Settings()
