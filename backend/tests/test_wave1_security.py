from __future__ import annotations

import io
from pathlib import Path
from typing import Optional

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.core import rate_limit as rl
from app.core.config import Settings, get_settings, validate_runtime_settings
from app.core.rate_limit import _client_ip, reset_rate_limit_state
from app.services.payments import online_payment_enabled, verify_webhook_secret
from tests.helpers import bearer, bootstrap, create_user, login, login_activated


def _post(client: TestClient, headers: dict, path: str, body: dict) -> dict:
    response = client.post(path, headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _make_request(peer: str, headers: Optional[dict[str, str]] = None) -> Request:
    raw_headers = [
        (key.lower().encode("latin-1"), value.encode("latin-1"))
        for key, value in (headers or {}).items()
    ]
    return Request({"type": "http", "method": "GET", "path": "/", "client": (peer, 1234), "headers": raw_headers})


def _fee_basics(client: TestClient, headers: dict) -> dict:
    """سنة وفصلان وصفّان وقسمان وثلاثة طلاب مع تسجيلهم."""
    year = _post(
        client,
        headers,
        "/api/v1/academic-years",
        {"name": "2027-2028", "start_date": "2027-09-01", "end_date": "2028-06-30", "is_active": True},
    )
    term = _post(
        client,
        headers,
        f"/api/v1/academic-years/{year['id']}/terms",
        {"name": "الفصل الأول", "seq": 1, "start_date": "2027-09-01", "end_date": "2027-12-31", "weight": 100},
    )
    year2 = _post(
        client,
        headers,
        "/api/v1/academic-years",
        {"name": "2028-2029", "start_date": "2028-09-01", "end_date": "2029-06-30", "is_active": False},
    )
    term2 = _post(
        client,
        headers,
        f"/api/v1/academic-years/{year2['id']}/terms",
        {"name": "الفصل الأول", "seq": 1, "start_date": "2028-09-01", "end_date": "2028-12-31", "weight": 100},
    )
    level1 = _post(client, headers, "/api/v1/grade-levels", {"name": "الصف الأول", "seq": 1})
    level2 = _post(client, headers, "/api/v1/grade-levels", {"name": "الصف الثاني", "seq": 2})
    section1 = _post(
        client,
        headers,
        "/api/v1/sections",
        {"academic_year_id": year["id"], "grade_level_id": level1["id"], "name": "أ"},
    )
    section2 = _post(
        client,
        headers,
        "/api/v1/sections",
        {"academic_year_id": year["id"], "grade_level_id": level2["id"], "name": "ب"},
    )
    students = {}
    for name, section in (("طالب أول", section1), ("طالبة ثانية", section1), ("طالب ثالث", section2)):
        student = _post(client, headers, "/api/v1/students", {"full_name": name})
        enrollment = _post(
            client,
            headers,
            "/api/v1/enrollments",
            {"student_id": student["id"], "academic_year_id": year["id"], "section_id": section["id"]},
        )
        students[name] = {"student": student, "enrollment": enrollment, "section": section}
    item = _post(
        client,
        headers,
        "/api/v1/fee-items",
        {"academic_year_id": year["id"], "name": "رسوم دراسية", "amount": "500"},
    )
    item_year2 = _post(
        client,
        headers,
        "/api/v1/fee-items",
        {"academic_year_id": year2["id"], "name": "رسوم سنة ثانية", "amount": "300"},
    )
    item_level2 = _post(
        client,
        headers,
        "/api/v1/fee-items",
        {
            "academic_year_id": year["id"],
            "name": "رسوم الصف الثاني",
            "amount": "200",
            "grade_level_id": level2["id"],
        },
    )
    return {
        "year": year,
        "term": term,
        "year2": year2,
        "term2": term2,
        "level1": level1,
        "level2": level2,
        "section1": section1,
        "section2": section2,
        "students": students,
        "item": item,
        "item_year2": item_year2,
        "item_level2": item_level2,
    }


def _invoice_body(basics: dict, name: str = "طالب أول", **overrides) -> dict:
    target = basics["students"][name]
    body = {
        "student_id": target["student"]["id"],
        "enrollment_id": target["enrollment"]["id"],
        "academic_year_id": basics["year"]["id"],
        "term_id": basics["term"]["id"],
        "issue_date": "2027-09-05",
        "due_date": "2027-10-05",
        "lines": [
            {
                "description": basics["item"]["name"],
                "quantity": 1,
                "unit_price": "500",
                "fee_item_id": basics["item"]["id"],
            }
        ],
    }
    body.update(overrides)
    return body


# ---------------------------------------------------------------- 1.1 voided invoice
def test_cannot_pay_voided_invoice(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    basics = _fee_basics(client, headers)
    invoice = _post(client, headers, "/api/v1/invoices", _invoice_body(basics))
    assert client.post(f"/api/v1/invoices/{invoice['id']}/pay?amount=200", headers=headers).status_code == 200
    voided = client.post(
        f"/api/v1/invoices/{invoice['id']}/void", headers=headers, json={"reason": "خطأ"}
    )
    assert voided.status_code == 200
    assert voided.json()["invoice"]["status"] == "voided"

    rejected = client.post(f"/api/v1/invoices/{invoice['id']}/pay", headers=headers)
    assert rejected.status_code == 409
    after = client.get(f"/api/v1/invoices/{invoice['id']}", headers=headers).json()
    assert after["status"] == "voided"
    assert after["paid_total"] == "0.00"


# ---------------------------------------------------------------- 1.3 numbering
def test_invoice_and_journal_numbers_increment(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    basics = _fee_basics(client, headers)
    first = _post(client, headers, "/api/v1/invoices", _invoice_body(basics, "طالب أول"))
    second = _post(client, headers, "/api/v1/invoices", _invoice_body(basics, "طالبة ثانية"))
    prefix = f"INV-{basics['year']['id']}-{basics['term']['id']}-"
    assert first["number"] == prefix + "0001"
    assert second["number"] == prefix + "0002"

    paid_first = client.post(f"/api/v1/invoices/{first['id']}/pay?amount=100", headers=headers)
    assert paid_first.status_code == 200
    paid_second = client.post(f"/api/v1/invoices/{second['id']}/pay?amount=50", headers=headers)
    assert paid_second.status_code == 200
    entries = client.get("/api/v1/journal-entries", headers=headers).json()
    assert [entry["number"] for entry in entries] == ["JRN-000001", "JRN-000002"]


# ---------------------------------------------------------------- 1.4 invoice integrity
def test_invoice_rejects_term_from_other_year(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    basics = _fee_basics(client, headers)
    body = _invoice_body(basics, term_id=basics["term2"]["id"])
    response = client.post("/api/v1/invoices", headers=headers, json=body)
    assert response.status_code == 422
    assert "الفصل الدراسي" in response.json()["detail"]


def test_invoice_rejects_fee_item_from_other_year(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    basics = _fee_basics(client, headers)
    other = basics["item_year2"]
    body = _invoice_body(
        basics,
        lines=[
            {
                "description": other["name"],
                "quantity": 1,
                "unit_price": "300",
                "fee_item_id": other["id"],
            }
        ],
    )
    response = client.post("/api/v1/invoices", headers=headers, json=body)
    assert response.status_code == 422
    assert "السنة الدراسية" in response.json()["detail"]


def test_fee_plan_rejects_fee_item_from_other_year(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    basics = _fee_basics(client, headers)
    response = client.post(
        "/api/v1/fee-plans",
        headers=headers,
        json={
            "academic_year_id": basics["year"]["id"],
            "name": "خطة خاطئة",
            "items": [{"fee_item_id": basics["item_year2"]["id"], "quantity": 1}],
        },
    )
    assert response.status_code == 422
    # The plan row must have been rolled back with the rejected item.
    plans = client.get(
        f"/api/v1/fee-plans?academic_year_id={basics['year']['id']}", headers=headers
    ).json()
    assert plans == []


def test_bulk_from_plan_respects_section_scope(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    basics = _fee_basics(client, headers)
    plan = _post(
        client,
        headers,
        "/api/v1/fee-plans",
        {
            "academic_year_id": basics["year"]["id"],
            "name": "خطة القسم أ",
            "section_id": basics["section1"]["id"],
            "items": [{"fee_item_id": basics["item"]["id"], "quantity": 1}],
        },
    )
    response = client.post(
        "/api/v1/invoices/bulk-from-plan",
        headers=headers,
        params={
            "academic_year_id": basics["year"]["id"],
            "term_id": basics["term"]["id"],
            "fee_plan_id": plan["id"],
            "due_date": "2027-10-20",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] == 2
    assert body["errors"] == []

    invoices = client.get(
        f"/api/v1/invoices?academic_year_id={basics['year']['id']}", headers=headers
    ).json()
    section1_ids = {
        basics["students"]["طالب أول"]["student"]["id"],
        basics["students"]["طالبة ثانية"]["student"]["id"],
    }
    assert {row["student_id"] for row in invoices} == section1_ids
    assert all(row["due_date"] == "2027-10-20" for row in invoices)

    # Running it again skips the already-invoiced students.
    again = client.post(
        "/api/v1/invoices/bulk-from-plan",
        headers=headers,
        params={
            "academic_year_id": basics["year"]["id"],
            "term_id": basics["term"]["id"],
            "fee_plan_id": plan["id"],
        },
    )
    assert again.status_code == 200
    assert again.json()["created"] == 0
    assert again.json()["skipped"] == 2

    # Asking for another section than the plan's section is rejected.
    conflict = client.post(
        "/api/v1/invoices/bulk-from-plan",
        headers=headers,
        params={
            "academic_year_id": basics["year"]["id"],
            "term_id": basics["term"]["id"],
            "fee_plan_id": plan["id"],
            "section_id": basics["section2"]["id"],
        },
    )
    assert conflict.status_code == 422


def test_bulk_from_plan_respects_grade_scope(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    basics = _fee_basics(client, headers)
    plan = _post(
        client,
        headers,
        "/api/v1/fee-plans",
        {
            "academic_year_id": basics["year"]["id"],
            "name": "خطة الصف الثاني",
            "grade_level_id": basics["level2"]["id"],
            "items": [{"fee_item_id": basics["item"]["id"], "quantity": 2}],
        },
    )
    response = client.post(
        "/api/v1/invoices/bulk-from-plan",
        headers=headers,
        params={
            "academic_year_id": basics["year"]["id"],
            "term_id": basics["term"]["id"],
            "fee_plan_id": plan["id"],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["created"] == 1
    invoices = client.get(
        f"/api/v1/invoices?academic_year_id={basics['year']['id']}", headers=headers
    ).json()
    assert [row["student_id"] for row in invoices] == [
        basics["students"]["طالب ثالث"]["student"]["id"]
    ]
    assert invoices[0]["total"] == "1000.00"


def test_bulk_from_plan_records_per_student_eligibility_errors(
    admin: dict, client: TestClient
) -> None:
    headers = admin["headers"]
    basics = _fee_basics(client, headers)
    plan = _post(
        client,
        headers,
        "/api/v1/fee-plans",
        {
            "academic_year_id": basics["year"]["id"],
            "name": "خطة القسم أ ببند الصف الثاني",
            "section_id": basics["section1"]["id"],
            "items": [{"fee_item_id": basics["item_level2"]["id"], "quantity": 1}],
        },
    )
    response = client.post(
        "/api/v1/invoices/bulk-from-plan",
        headers=headers,
        params={
            "academic_year_id": basics["year"]["id"],
            "term_id": basics["term"]["id"],
            "fee_plan_id": plan["id"],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] == 0
    assert len(body["errors"]) == 2
    assert client.get(
        f"/api/v1/invoices?academic_year_id={basics['year']['id']}", headers=headers
    ).json() == []


def test_bulk_from_plan_rejects_past_due_date(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    basics = _fee_basics(client, headers)
    plan = _post(
        client,
        headers,
        "/api/v1/fee-plans",
        {
            "academic_year_id": basics["year"]["id"],
            "name": "خطة",
            "items": [{"fee_item_id": basics["item"]["id"], "quantity": 1}],
        },
    )
    response = client.post(
        "/api/v1/invoices/bulk-from-plan",
        headers=headers,
        params={
            "academic_year_id": basics["year"]["id"],
            "term_id": basics["term"]["id"],
            "fee_plan_id": plan["id"],
            "due_date": "2020-01-01",
        },
    )
    assert response.status_code == 422


# ---------------------------------------------------------------- 1.5 rate limiting
def test_client_ip_ignores_forwarded_headers_from_untrusted_peer(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "trusted_proxies", "")
    request = _make_request("192.168.1.10", {"X-Forwarded-For": "203.0.113.9", "X-Real-IP": "203.0.113.9"})
    assert _client_ip(request) == "192.168.1.10"

    monkeypatch.setattr(settings, "trusted_proxies", "10.0.0.0/8")
    rl._parse_networks.cache_clear()
    trusted = _make_request("10.0.0.5", {"X-Forwarded-For": "203.0.113.9, 10.0.0.5"})
    assert _client_ip(trusted) == "203.0.113.9"
    untrusted = _make_request("192.168.1.10", {"X-Forwarded-For": "203.0.113.9"})
    assert _client_ip(untrusted) == "192.168.1.10"
    rl._parse_networks.cache_clear()


def test_login_throttle_locks_account_after_ten_failures(client: TestClient) -> None:
    bootstrap(client)
    wrong = {"username": "admin", "password": "wrong-password", "school_code": "NOOR"}
    for _ in range(rl.LOGIN_MAX_FAILURES):
        response = client.post("/api/v1/auth/login", json=wrong)
        assert response.status_code == 401

    blocked = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Admin@12345", "school_code": "NOOR"},
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers

    # Another account / school combination is not affected.
    reset_rate_limit_state()
    ok = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Admin@12345", "school_code": "NOOR"},
    )
    assert ok.status_code == 200


def test_login_throttle_counts_unknown_users_and_resets_on_success(client: TestClient) -> None:
    bootstrap(client)
    ghost = {"username": "ghost", "password": "whatever", "school_code": "NOOR"}
    for _ in range(rl.LOGIN_MAX_FAILURES):
        assert client.post("/api/v1/auth/login", json=ghost).status_code == 401
    assert client.post("/api/v1/auth/login", json=ghost).status_code == 429

    # A successful login clears the failure counter for that account+IP.
    reset_rate_limit_state()
    wrong = {"username": "admin", "password": "nope", "school_code": "NOOR"}
    for _ in range(rl.LOGIN_MAX_FAILURES - 1):
        assert client.post("/api/v1/auth/login", json=wrong).status_code == 401
    assert client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Admin@12345", "school_code": "NOOR"},
    ).status_code == 200
    for _ in range(rl.LOGIN_MAX_FAILURES - 1):
        assert client.post("/api/v1/auth/login", json=wrong).status_code == 401
    assert client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Admin@12345", "school_code": "NOOR"},
    ).status_code == 200


# ---------------------------------------------------------------- 1.6 attachments
def test_attachment_upload_limits_and_download_headers(
    admin: dict, client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    headers = admin["headers"]
    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    monkeypatch.setattr(settings, "upload_max_bytes", 16)

    def upload(name: str, content: bytes, content_type: str = "application/octet-stream"):
        return client.post(
            "/api/v1/attachments",
            headers=headers,
            data={"entity_type": "student", "entity_id": "1"},
            files={"file": (name, io.BytesIO(content), content_type)},
        )

    bad_ext = upload("payload.exe", b"x")
    assert bad_ext.status_code == 415

    too_big = upload("notes.txt", b"a" * 32)
    assert too_big.status_code == 413
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []

    ok = upload("notes.txt", b"hello", content_type="text/html")
    assert ok.status_code == 201, ok.text
    att_id = ok.json()["id"]
    download = client.get(f"/api/v1/attachments/{att_id}/download", headers=headers)
    assert download.status_code == 200
    assert download.content == b"hello"
    assert "attachment" in download.headers["content-disposition"]
    # MIME type is derived from the whitelisted extension, not the client header.
    assert download.headers["content-type"].startswith("text/plain")


# ---------------------------------------------------------------- 1.7 production config
def _prod_settings(**overrides) -> Settings:
    values = {
        "environment": "production",
        "jwt_secret": "s" * 40,
        "cors_origins": "https://school.example.com",
        "payment_provider": "stripe",
        "payment_webhook_secret": "whsec_test_secret",
    }
    values.update(overrides)
    return Settings(**values)


def test_production_settings_validation() -> None:
    validate_runtime_settings(_prod_settings())

    with pytest.raises(RuntimeError):
        validate_runtime_settings(_prod_settings(jwt_secret="short"))
    with pytest.raises(RuntimeError):
        validate_runtime_settings(_prod_settings(jwt_secret="dev-insecure-secret-change-me"))
    with pytest.raises(RuntimeError):
        validate_runtime_settings(_prod_settings(payment_provider="mock"))
    with pytest.raises(RuntimeError):
        validate_runtime_settings(_prod_settings(payment_webhook_secret="  "))
    with pytest.raises(RuntimeError):
        validate_runtime_settings(_prod_settings(cors_origins="*"))

    # Development keeps permissive defaults.
    validate_runtime_settings(Settings(environment="development", payment_provider="mock"))


def test_webhook_secret_required_in_production(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "payment_provider", "stripe")
    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(settings, "payment_webhook_secret", "")
    assert verify_webhook_secret(None) is False
    assert verify_webhook_secret("anything") is False

    monkeypatch.setattr(settings, "payment_provider", "mock")
    assert verify_webhook_secret(None) is True

    monkeypatch.setattr(settings, "environment", "production")
    assert verify_webhook_secret(None) is False
    assert verify_webhook_secret("anything") is False

    monkeypatch.setattr(settings, "payment_webhook_secret", "topsecret")
    assert verify_webhook_secret("wrong") is False
    assert verify_webhook_secret("topsecret") is True


def test_online_payment_disabled_outside_development_mock(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "payment_provider", "mock")
    monkeypatch.setattr(settings, "environment", "development")
    assert online_payment_enabled() is True

    monkeypatch.setattr(settings, "environment", "production")
    assert online_payment_enabled() is False

    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(settings, "payment_provider", "stripe")
    assert online_payment_enabled() is False


# ---------------------------------------------------------------- 1.8 token revocation
def test_logout_revokes_access_tokens(admin: dict, client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/logout", json={"refresh_token": admin["refresh_token"]}
    )
    assert response.status_code == 200
    assert client.get("/api/v1/auth/me", headers=admin["headers"]).status_code == 401
    assert client.get("/api/v1/students", headers=admin["headers"]).status_code == 401


def test_refresh_reuse_revokes_all_sessions(admin: dict, client: TestClient) -> None:
    first = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": admin["refresh_token"]}
    )
    assert first.status_code == 200
    rotated = first.json()

    reuse = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": admin["refresh_token"]}
    )
    assert reuse.status_code == 401
    # Both the rotated refresh token and its access token are now dead.
    assert client.post(
        "/api/v1/auth/refresh", json={"refresh_token": rotated["refresh_token"]}
    ).status_code == 401
    assert client.get(
        "/api/v1/auth/me", headers=bearer(rotated["access_token"])
    ).status_code == 401


# ---------------------------------------------------------------- 1.9 password change
def test_must_change_password_is_enforced_and_change_revokes_sessions(
    admin: dict, client: TestClient
) -> None:
    headers = admin["headers"]
    created = create_user(client, headers, "admin", "forced_user")
    assert created["must_change_password"] is True

    logged = login(client, "forced_user", "User@12345")
    assert logged["user"]["must_change_password"] is True
    temp_headers = bearer(logged["access_token"])

    blocked = client.get("/api/v1/students", headers=temp_headers)
    assert blocked.status_code == 403
    assert "كلمة المرور" in blocked.json()["detail"]

    # Reading the profile and changing the password stay available.
    me = client.get("/api/v1/auth/me", headers=temp_headers)
    assert me.status_code == 200
    assert me.json()["must_change_password"] is True

    wrong_old = client.post(
        "/api/v1/auth/change-password",
        headers=temp_headers,
        json={"current_password": "bad-password", "new_password": "NewPass@123"},
    )
    assert wrong_old.status_code == 400
    too_short = client.post(
        "/api/v1/auth/change-password",
        headers=temp_headers,
        json={"current_password": "User@12345", "new_password": "short"},
    )
    assert too_short.status_code == 422
    same = client.post(
        "/api/v1/auth/change-password",
        headers=temp_headers,
        json={"current_password": "User@12345", "new_password": "User@12345"},
    )
    assert same.status_code == 422

    changed = client.post(
        "/api/v1/auth/change-password",
        headers=temp_headers,
        json={"current_password": "User@12345", "new_password": "NewPass@123"},
    )
    assert changed.status_code == 200, changed.text
    fresh = changed.json()
    assert fresh["access_token"] != logged["access_token"]

    # Old tokens die, new tokens can use the system.
    assert client.get("/api/v1/students", headers=temp_headers).status_code == 401
    assert client.get("/api/v1/auth/me", headers=bearer(fresh["access_token"])).status_code == 200
    assert client.get("/api/v1/students", headers=bearer(fresh["access_token"])).status_code == 200
    assert client.post(
        "/api/v1/auth/refresh", json={"refresh_token": logged["refresh_token"]}
    ).status_code == 401


def test_admin_password_reset_and_deactivation_revoke_sessions(
    admin: dict, client: TestClient
) -> None:
    headers = admin["headers"]
    created = create_user(client, headers, "admin", "reset_target")
    active = login_activated(client, "reset_target", "User@12345")
    active_headers = bearer(active["access_token"])

    # Admin password reset: forces a change and kills existing sessions.
    reset = client.patch(
        f"/api/v1/users/{created['id']}",
        headers=headers,
        json={"password": "TempReset@123"},
    )
    assert reset.status_code == 200, reset.text
    assert reset.json()["must_change_password"] is True
    assert client.get("/api/v1/students", headers=active_headers).status_code == 401

    relogin = login(client, "reset_target", "TempReset@123")
    assert relogin["user"]["must_change_password"] is True
    changed = client.post(
        "/api/v1/auth/change-password",
        headers=bearer(relogin["access_token"]),
        json={"current_password": "TempReset@123", "new_password": "FinalPass@123"},
    )
    assert changed.status_code == 200
    live_headers = bearer(changed.json()["access_token"])
    assert client.get("/api/v1/students", headers=live_headers).status_code == 200

    # Deactivation invalidates the token; re-activation does not revive it.
    deactivated = client.patch(
        f"/api/v1/users/{created['id']}", headers=headers, json={"is_active": False}
    )
    assert deactivated.status_code == 200
    assert client.get("/api/v1/students", headers=live_headers).status_code == 401
    reactivated = client.patch(
        f"/api/v1/users/{created['id']}", headers=headers, json={"is_active": True}
    )
    assert reactivated.status_code == 200
    assert client.get("/api/v1/students", headers=live_headers).status_code == 401
