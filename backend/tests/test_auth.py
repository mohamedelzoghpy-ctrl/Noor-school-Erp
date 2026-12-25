from fastapi.testclient import TestClient

from tests.helpers import BOOTSTRAP_PAYLOAD, bearer, bootstrap, login


def test_bootstrap_status_then_bootstrap(client: TestClient) -> None:
    status_response = client.get("/api/v1/auth/bootstrap/status")
    assert status_response.status_code == 200
    assert status_response.json() == {"needs_setup": True}

    data = bootstrap(client)
    assert data["user"]["username"] == "admin"
    assert data["user"]["role_code"] == "admin"
    assert data["user"]["school"]["code"] == "NOOR"
    assert "users.manage" in data["user"]["permissions"]
    assert "students.manage" in data["user"]["permissions"]

    after = client.get("/api/v1/auth/bootstrap/status")
    assert after.json() == {"needs_setup": False}


def test_bootstrap_twice_conflicts(client: TestClient) -> None:
    bootstrap(client)
    second = client.post("/api/v1/auth/bootstrap", json=BOOTSTRAP_PAYLOAD)
    assert second.status_code == 409


def test_login_and_me(client: TestClient) -> None:
    bootstrap(client)
    data = login(client, "admin", "Admin@12345", "NOOR")
    assert data["user"]["full_name"] == "مدير المدرسة"
    assert data["token_type"] == "bearer"

    me = client.get("/api/v1/auth/me", headers=bearer(data["access_token"]))
    assert me.status_code == 200
    body = me.json()
    assert body["username"] == "admin"
    assert body["school"]["code"] == "NOOR"
    assert isinstance(body["permissions"], list)


def test_login_with_single_school_without_code(client: TestClient) -> None:
    bootstrap(client)
    data = login(client, "admin", "Admin@12345")
    assert data["access_token"]


def test_login_wrong_password(client: TestClient) -> None:
    bootstrap(client)
    wrong = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "wrong-password"}
    )
    assert wrong.status_code == 401

    unknown_school = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Admin@12345", "school_code": "OTHER"},
    )
    assert unknown_school.status_code == 401


def test_refresh_rotates_and_detects_token_reuse(client: TestClient) -> None:
    data = bootstrap(client)
    refreshed = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": data["refresh_token"]}
    )
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["refresh_token"] != data["refresh_token"]
    assert new_tokens["access_token"]

    # Reusing a rotated token is treated as theft: the whole token family dies.
    reused = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": data["refresh_token"]}
    )
    assert reused.status_code == 401

    rejected = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": new_tokens["refresh_token"]}
    )
    assert rejected.status_code == 401

    # The access token issued from the rotated token is revoked as well.
    me = client.get("/api/v1/auth/me", headers=bearer(new_tokens["access_token"]))
    assert me.status_code == 401


def test_refresh_rejects_access_token(client: TestClient) -> None:
    data = bootstrap(client)
    response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": data["access_token"]}
    )
    assert response.status_code == 401


def test_logout_revokes_refresh_token(client: TestClient) -> None:
    data = bootstrap(client)
    logout = client.post(
        "/api/v1/auth/logout", json={"refresh_token": data["refresh_token"]}
    )
    assert logout.status_code == 200
    after = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": data["refresh_token"]}
    )
    assert after.status_code == 401


def test_protected_route_requires_token(client: TestClient) -> None:
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/students").status_code == 401
    assert (
        client.get("/api/v1/students", headers=bearer("not-a-token")).status_code == 401
    )


def test_inactive_user_cannot_login(admin: dict, client: TestClient) -> None:
    from tests.helpers import create_user

    user = create_user(client, admin["headers"], "teacher", "teacher1")
    deactivate = client.patch(
        f"/api/v1/users/{user['id']}",
        headers=admin["headers"],
        json={"is_active": False},
    )
    assert deactivate.status_code == 200

    response = client.post(
        "/api/v1/auth/login", json={"username": "teacher1", "password": "User@12345"}
    )
    assert response.status_code == 403


def test_admin_cannot_deactivate_self(admin: dict, client: TestClient) -> None:
    response = client.patch(
        f"/api/v1/users/{admin['user']['id']}",
        headers=admin["headers"],
        json={"is_active": False},
    )
    assert response.status_code == 400
