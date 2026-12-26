import os

# متغيرات اختبارات PostgreSQL: مدير الخادم وقاعدة بيانات للاختبار (منفصلة عن بيانات التطوير)
os.environ.setdefault(
    "ITEST_ADMIN_URL",
    "postgresql+psycopg://school_erp:school_erp@db:5432/postgres",
)
os.environ.setdefault(
    "ITEST_APP_URL",
    "postgresql+psycopg://school_erp:school_erp@db:5432/school_erp_itest",
)
os.environ.setdefault("ITEST_DB_NAME", "school_erp_itest")


# قيم اختبارية سريعة قبل تحميل الإعدادات
os.environ.setdefault("PASSWORD_ITERATIONS", "1000")
os.environ.setdefault("JWT_SECRET", "test-secret-key")
# Existing tests authenticate with bearer headers; cookie-session tests enable it explicitly.
os.environ.setdefault("COOKIE_AUTH_ENABLED", "0")

from typing import Iterator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.models  # noqa: E402, F401
from app.core.rate_limit import rate_limit, reset_rate_limit_state  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from tests.helpers import bearer, bootstrap  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_rate_limit_state() -> Iterator[None]:
    """Keep login/rate-limit counters isolated between tests."""
    reset_rate_limit_state()
    yield
    reset_rate_limit_state()


@pytest.fixture()
def db_factory() -> Iterator[sessionmaker]:
    """مصنع جلسات على قاعدة SQLite في الذاكرة مع كل جداول التطبيق."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
    yield factory
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def client(db_factory: sessionmaker) -> Iterator[TestClient]:
    def override_get_db() -> Iterator[Session]:
        db = db_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[rate_limit] = lambda: None
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def admin(client: TestClient) -> dict:
    """مدرسة مُهيّأة + مدير عام مسجل الدخول."""
    data = bootstrap(client)
    return {
        "client": client,
        "token": data["access_token"],
        "refresh_token": data["refresh_token"],
        "headers": bearer(data["access_token"]),
        "user": data["user"],
    }
