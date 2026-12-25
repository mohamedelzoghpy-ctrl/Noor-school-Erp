from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.core.time import today_in
from app.models import RefreshToken
from app.services.sessions import purge_expired_tokens
from tests.helpers import bearer, bootstrap, create_user, login_activated


def _headers(client: TestClient) -> dict:
    return bearer(bootstrap(client)["access_token"])


def test_login_username_is_case_insensitive(client: TestClient) -> None:
    _headers(client)
    res = client.post(
        "/api/v1/auth/login",
        json={"username": "ADMIN", "password": "Admin@12345", "school_code": "NOOR"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["user"]["username"] == "admin"


def test_users_manage_cannot_escalate_permissions(client: TestClient) -> None:
    headers = _headers(client)
    roles = client.get("/api/v1/users/roles", headers=headers).json()
    registrar = next(r for r in roles if r["code"] == "registrar")
    teacher = next(r for r in roles if r["code"] == "teacher")
    admin_role = next(r for r in roles if r["code"] == "admin")

    # The admin limits the registrar role to user management permissions only.
    put = client.put(
        f"/api/v1/users/roles/{registrar['id']}/permissions",
        headers=headers,
        json=["users.view", "users.manage"],
    )
    assert put.status_code == 200, put.text

    create_user(client, headers, "registrar", "mgr1")
    tok = login_activated(client, "mgr1", "User@12345", "NOOR")
    mheaders = bearer(tok["access_token"])
    me = client.get("/api/v1/auth/me", headers=mheaders).json()

    # Cannot edit own role permissions.
    assert (
        client.put(
            f"/api/v1/users/roles/{registrar['id']}/permissions",
            headers=mheaders,
            json=["users.view"],
        ).status_code
        == 403
    )
    # Cannot grant a permission they do not hold.
    assert (
        client.put(
            f"/api/v1/users/roles/{teacher['id']}/permissions",
            headers=mheaders,
            json=["students.manage"],
        ).status_code
        == 403
    )
    # Cannot promote themselves to a more privileged role.
    assert (
        client.patch(
            f"/api/v1/users/{me['id']}",
            headers=mheaders,
            json={"role_id": admin_role["id"]},
        ).status_code
        == 400
    )
    # Cannot reset the password of a higher-privileged user.
    admin_id = client.get("/api/v1/auth/me", headers=headers).json()["id"]
    assert (
        client.patch(
            f"/api/v1/users/{admin_id}",
            headers=mheaders,
            json={"password": "Hacked@12345"},
        ).status_code
        == 403
    )


def test_school_today_uses_school_timezone() -> None:
    assert today_in("Africa/Cairo") == datetime.now(ZoneInfo("Africa/Cairo")).date()
    assert today_in("Invalid/Zone") == datetime.now(timezone.utc).date()


def test_purge_expired_tokens(client: TestClient, db_factory) -> None:
    data = bootstrap(client)
    user_id = data["user"]["id"]
    db = db_factory()
    try:
        db.add(
            RefreshToken(
                user_id=user_id,
                jti="expired-jti",
                expires_at=datetime.now(timezone.utc) - timedelta(days=1),
            )
        )
        db.commit()
        assert purge_expired_tokens(db, user_id) == 1
        db.commit()
        assert purge_expired_tokens(db, user_id) == 0
    finally:
        db.close()
