from __future__ import annotations

from typing import Dict, Optional

from fastapi.testclient import TestClient

BOOTSTRAP_PAYLOAD = {
    "school_name": "مدرسة النور",
    "school_code": "NOOR",
    "admin_username": "admin",
    "admin_password": "Admin@12345",
    "admin_full_name": "مدير المدرسة",
}


def bootstrap(client: TestClient, **overrides) -> dict:
    response = client.post(
        "/api/v1/auth/bootstrap", json={**BOOTSTRAP_PAYLOAD, **overrides}
    )
    assert response.status_code == 201, response.text
    return response.json()


def bearer(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login(
    client: TestClient,
    username: str,
    password: str,
    school_code: Optional[str] = None,
) -> dict:
    payload: dict = {"username": username, "password": password}
    if school_code is not None:
        payload["school_code"] = school_code
    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def create_user(
    client: TestClient,
    admin_headers: Dict[str, str],
    role_code: str,
    username: str,
    password: str = "User@12345",
) -> dict:
    """ينشئ مستخدمًا بدور معين عبر API الإدارة."""
    roles = client.get("/api/v1/users/roles", headers=admin_headers).json()
    role_id = next(role["id"] for role in roles if role["code"] == role_code)
    response = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "username": username,
            "password": password,
            "full_name": f"مستخدم {username}",
            "role_id": role_id,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()
