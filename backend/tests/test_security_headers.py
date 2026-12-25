from fastapi.testclient import TestClient


def test_api_responses_include_security_headers(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in response.headers["Permissions-Policy"]
    assert response.headers["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert response.headers["X-Request-ID"]

    unauthenticated = client.get("/api/v1/auth/bootstrap/status")
    assert unauthenticated.status_code == 200
    assert unauthenticated.headers["X-Content-Type-Options"] == "nosniff"
    assert unauthenticated.headers["Content-Security-Policy"]


def test_root_and_docs_do_not_get_strict_api_csp(client: TestClient) -> None:
    root = client.get("/")
    assert root.status_code == 200
    assert root.headers["X-Content-Type-Options"] == "nosniff"
    assert root.headers["X-Frame-Options"] == "DENY"
    # Docs/OpenAPI pages need their own asset policy, so the API CSP is not applied globally.
    assert "Content-Security-Policy" not in root.headers
