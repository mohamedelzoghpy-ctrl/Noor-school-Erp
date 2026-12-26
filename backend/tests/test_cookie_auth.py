from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.helpers import BOOTSTRAP_PAYLOAD, bearer, bootstrap


@pytest.fixture()
def cookie_auth(monkeypatch):
    monkeypatch.setattr(get_settings(), "cookie_auth_enabled", True)


def _set_cookies(response) -> list[str]:
    return response.headers.get_list("set-cookie")


def _cookie_value(response, name: str) -> str | None:
    for header in _set_cookies(response):
        if header.startswith(f"{name}="):
            return header.split(";", 1)[0].split("=", 1)[1]
    return None


def test_cookie_session_authenticates_and_requires_csrf(client: TestClient, cookie_auth) -> None:
    res = client.post("/api/v1/auth/bootstrap", json=BOOTSTRAP_PAYLOAD)
    assert res.status_code == 201, res.text
    cookies = _set_cookies(res)
    access = next(header for header in cookies if header.startswith("school_erp_access="))
    refresh = next(header for header in cookies if header.startswith("school_erp_refresh="))
    csrf_cookie = next(header for header in cookies if header.startswith("school_erp_csrf="))
    assert "HttpOnly" in access and "HttpOnly" in refresh
    assert "HttpOnly" not in csrf_cookie
    assert "SameSite=lax" in access
    assert "Path=/api/v1/auth" in refresh
    assert "Secure" not in access
    csrf = _cookie_value(res, "school_erp_csrf")
    assert csrf

    # The HttpOnly cookie alone authenticates safe requests.
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text

    # Cookie-authenticated writes need the CSRF header.
    student = {"full_name": "طالب كوكي"}
    assert client.post("/api/v1/students", json=student).status_code == 403
    created = client.post("/api/v1/students", json=student, headers={"X-CSRF-Token": csrf})
    assert created.status_code == 201, created.text

    # Refresh uses the refresh cookie, needs CSRF, and rotates both cookies.
    assert client.post("/api/v1/auth/refresh", json={}).status_code == 403
    refreshed = client.post("/api/v1/auth/refresh", json={}, headers={"X-CSRF-Token": csrf})
    assert refreshed.status_code == 200, refreshed.text
    new_csrf = _cookie_value(refreshed, "school_erp_csrf")
    assert new_csrf and new_csrf != csrf

    # Logout clears the cookies and revokes the session.
    out = client.post("/api/v1/auth/logout", json={}, headers={"X-CSRF-Token": new_csrf})
    assert out.status_code == 200, out.text
    cleared = _set_cookies(out)
    assert any(
        header.startswith("school_erp_access=") and "Max-Age=0" in header for header in cleared
    )
    assert client.get("/api/v1/auth/me").status_code == 401


def test_bearer_header_still_works_with_cookie_auth(client: TestClient, cookie_auth) -> None:
    data = bootstrap(client)
    created = client.post(
        "/api/v1/students",
        json={"full_name": "طالب توكن"},
        headers=bearer(data["access_token"]),
    )
    assert created.status_code == 201, created.text
