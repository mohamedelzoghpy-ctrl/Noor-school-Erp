from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base


def test_root_returns_app_info(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["app"] == "School ERP API"
    assert body["health"] == "/api/v1/health"


def test_liveness_does_not_need_database(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_reports_database_up(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "up"


def test_health_returns_503_when_database_is_down(client: TestClient) -> None:
    from app.db.session import get_db
    from app.main import app

    class BrokenDB:
        def execute(self, *args, **kwargs):
            raise RuntimeError("database down")

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = lambda: BrokenDB()
    try:
        response = client.get("/api/v1/health")
        assert response.status_code == 503
        body = response.json()
        assert body["status"] == "degraded"
        assert body["database"] == "down"
    finally:
        if previous is not None:
            app.dependency_overrides[get_db] = previous
        else:
            app.dependency_overrides.pop(get_db, None)


def test_core_models_create_tables() -> None:
    """النماذج صالحة وقابلة لإنشاء الجداول."""
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)

    tables = set(Base.metadata.tables)
    assert {
        "schools",
        "roles",
        "permissions",
        "role_permissions",
        "users",
        "audit_logs",
    } <= tables
