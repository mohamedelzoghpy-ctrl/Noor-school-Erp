from __future__ import annotations

import io

from fastapi.testclient import TestClient

from tests.helpers import bearer, bootstrap, login_activated


def _headers(client: TestClient) -> dict:
    data = bootstrap(client)
    return bearer(data["access_token"])


def test_audit_logs_list(client: TestClient) -> None:
    headers = _headers(client)
    # bootstrap itself creates audit-worthy actions? not required; create a student to produce audit
    res = client.post(
        "/api/v1/students",
        headers=headers,
        json={"full_name": "طالب تدقيق"},
    )
    assert res.status_code == 201
    logs = client.get("/api/v1/audit-logs", headers=headers)
    assert logs.status_code == 200
    body = logs.json()
    assert isinstance(body, list)
    assert any(row["entity"] == "student" for row in body)


def test_student_import_csv(client: TestClient) -> None:
    headers = _headers(client)
    csv_text = "student_no,full_name,gender,status\nS100,Ali,male,active\n,Noor,female,active\n"
    files = {"file": ("students.csv", io.BytesIO(csv_text.encode("utf-8-sig")), "text/csv")}
    res = client.post("/api/v1/students/import", headers=headers, files=files)
    assert res.status_code == 200
    body = res.json()
    assert body["created"] == 2
    # duplicate student_no should be skipped
    res2 = client.post("/api/v1/students/import", headers=headers, files=files)
    assert res2.status_code == 200
    assert res2.json()["skipped"] >= 1


def test_attachment_upload_list_download(client: TestClient) -> None:
    headers = _headers(client)
    student = client.post("/api/v1/students", headers=headers, json={"full_name": "طالب ملف"}).json()
    files = {"file": ("note.txt", io.BytesIO(b"hello"), "text/plain")}
    data = {"entity_type": "student", "entity_id": str(student["id"])}
    up = client.post("/api/v1/attachments", headers=headers, data=data, files=files)
    assert up.status_code == 201
    att_id = up.json()["id"]

    listing = client.get(
        "/api/v1/attachments",
        headers=headers,
        params={"entity_type": "student", "entity_id": student["id"]},
    )
    assert listing.status_code == 200
    assert any(a["id"] == att_id for a in listing.json())

    dl = client.get(f"/api/v1/attachments/{att_id}/download", headers=headers)
    assert dl.status_code == 200
    assert dl.content == b"hello"

def test_portal_online_payment_mock(client: TestClient) -> None:
    headers = _headers(client)
    # إعداد بيانات أساسية: سنة/فصل/صف/قسم/طالب/تسجيل/بند/فاتورة
    year = client.post("/api/v1/academic-years", headers=headers, json={"name": "2026-2027", "start_date": "2026-09-01", "end_date": "2027-06-30"}).json()
    term = client.post(f"/api/v1/academic-years/{year['id']}/terms", headers=headers, json={"name": "T1", "start_date": "2026-09-01", "end_date": "2026-12-31"}).json()
    level = client.post("/api/v1/grade-levels", headers=headers, json={"name": "G1", "sort_order": 1}).json()
    section = client.post("/api/v1/sections", headers=headers, json={"name": "A", "academic_year_id": year["id"], "grade_level_id": level["id"]}).json()
    student = client.post("/api/v1/students", headers=headers, json={"full_name": "طالب دفع"}).json()
    enrollment = client.post("/api/v1/enrollments", headers=headers, json={"student_id": student["id"], "academic_year_id": year["id"], "section_id": section["id"]}).json()
    fee_item = client.post("/api/v1/fee-items", headers=headers, json={"academic_year_id": year["id"], "name": "رسوم", "amount": "100.00"}).json()
    inv = client.post("/api/v1/invoices", headers=headers, json={
        "student_id": student["id"], "enrollment_id": enrollment["id"], "academic_year_id": year["id"], "term_id": term["id"],
        "issue_date": "2026-09-01", "due_date": "2026-09-10",
        "lines": [{"fee_item_id": fee_item["id"], "description": "رسوم", "quantity": 1, "unit_price": "100.00"}],
    }).json()
    # إنشاء حساب ولي أمر وربطه
    guardian = client.post("/api/v1/guardians", headers=headers, json={"full_name": "ولي أمر", "phone": "050"}).json()
    client.post(f"/api/v1/students/{student['id']}/guardians", headers=headers, json={"guardian_id": guardian["id"], "relation": "father", "is_primary": True})
    client.post(f"/api/v1/guardians/{guardian['id']}/portal-account", headers=headers, json={"username": "guardian1", "password": "pass12345"})
    # دخول ولي الأمر
    gtok = login_activated(client, "guardian1", "pass12345", "NOOR")
    gheaders = bearer(gtok["access_token"])

    pay = client.post(f"/api/v1/portal/invoices/{inv['id']}/pay-online", headers=gheaders)
    assert pay.status_code == 200
    body = pay.json()
    assert body["provider"] == "mock"
    assert body["checkout_url"] is None
    # إكمال الدفع (mock) يتطلب POST مع جلسة مالك الدفع
    assert client.post(f"/api/v1/portal/payments/{body['provider_ref']}/mock-complete").status_code == 401
    done = client.post(
        f"/api/v1/portal/payments/{body['provider_ref']}/mock-complete", headers=gheaders
    )
    assert done.status_code == 200
    assert done.json()["status"] == "completed"
    # إعادة الإكمال آمنة (idempotent)
    again = client.post(
        f"/api/v1/portal/payments/{body['provider_ref']}/mock-complete", headers=gheaders
    )
    assert again.status_code == 200
    # الفاتورة أصبحت مدفوعة
    inv2 = client.get(f"/api/v1/invoices/{inv['id']}", headers=headers)
    assert inv2.status_code == 200
    assert inv2.json()["status"] == "paid"


def test_attachment_delete(client: TestClient) -> None:
    headers = _headers(client)
    student = client.post("/api/v1/students", headers=headers, json={"full_name": "طالب حذف"}).json()
    files = {"file": ("note.txt", io.BytesIO(b"hello"), "text/plain")}
    data = {"entity_type": "student", "entity_id": str(student["id"])}
    up = client.post("/api/v1/attachments", headers=headers, data=data, files=files)
    assert up.status_code == 201
    att_id = up.json()["id"]

    dl = client.delete(f"/api/v1/attachments/{att_id}", headers=headers)
    assert dl.status_code == 204

    listing = client.get(
        "/api/v1/attachments",
        headers=headers,
        params={"entity_type": "student", "entity_id": student["id"]},
    )
    assert listing.status_code == 200
    assert all(a["id"] != att_id for a in listing.json())


def test_payment_webhook_completes(client: TestClient) -> None:
    headers = _headers(client)
    year = client.post("/api/v1/academic-years", headers=headers, json={"name": "2026-2027", "start_date": "2026-09-01", "end_date": "2027-06-30"}).json()
    term = client.post(f"/api/v1/academic-years/{year['id']}/terms", headers=headers, json={"name": "T1", "start_date": "2026-09-01", "end_date": "2026-12-31"}).json()
    level = client.post("/api/v1/grade-levels", headers=headers, json={"name": "G1", "sort_order": 1}).json()
    section = client.post("/api/v1/sections", headers=headers, json={"name": "A", "academic_year_id": year["id"], "grade_level_id": level["id"]}).json()
    student = client.post("/api/v1/students", headers=headers, json={"full_name": "طالب webhook"}).json()
    enrollment = client.post("/api/v1/enrollments", headers=headers, json={"student_id": student["id"], "academic_year_id": year["id"], "section_id": section["id"]}).json()
    fee_item = client.post("/api/v1/fee-items", headers=headers, json={"academic_year_id": year["id"], "name": "رسوم", "amount": "100.00"}).json()
    inv = client.post("/api/v1/invoices", headers=headers, json={
        "student_id": student["id"], "enrollment_id": enrollment["id"], "academic_year_id": year["id"], "term_id": term["id"],
        "issue_date": "2026-09-01", "due_date": "2026-09-10",
        "lines": [{"fee_item_id": fee_item["id"], "description": "رسوم", "quantity": 1, "unit_price": "100.00"}],
    }).json()
    guardian = client.post("/api/v1/guardians", headers=headers, json={"full_name": "ولي أمر", "phone": "050"}).json()
    client.post(f"/api/v1/students/{student['id']}/guardians", headers=headers, json={"guardian_id": guardian["id"], "relation": "father", "is_primary": True})
    client.post(f"/api/v1/guardians/{guardian['id']}/portal-account", headers=headers, json={"username": "guardian2", "password": "pass12345"})
    from tests.helpers import bearer
    gtok = login_activated(client, "guardian2", "pass12345", "NOOR")
    gheaders = bearer(gtok["access_token"])

    pay = client.post(f"/api/v1/portal/invoices/{inv['id']}/pay-online", headers=gheaders)
    assert pay.status_code == 200
    ref = pay.json()["provider_ref"]

    valid = {"provider_ref": ref, "event": "payment.succeeded", "amount": "100.00", "currency": "EGP", "provider": "mock"}
    # بدون مؤشر نجاح واضح: مرفوض
    assert client.post("/api/v1/payments/webhook", json={"provider_ref": ref}).status_code == 422
    # فشل عملية: لا يغيّر حالة الدفع
    assert client.post("/api/v1/payments/webhook", json={**valid, "event": "payment.failed"}).status_code == 422
    # مبلغ أو عملة أو مزود لا يطابق العملية: مرفوض
    assert client.post("/api/v1/payments/webhook", json={**valid, "amount": "50.00"}).status_code == 422
    assert client.post("/api/v1/payments/webhook", json={**valid, "amount": None}).status_code == 422
    assert client.post("/api/v1/payments/webhook", json={**valid, "currency": "USD"}).status_code == 422
    assert client.post("/api/v1/payments/webhook", json={**valid, "provider": "other"}).status_code == 422
    paid_before = client.get(f"/api/v1/invoices/{inv['id']}", headers=headers).json()["status"]
    assert paid_before == "issued"

    wh = client.post("/api/v1/payments/webhook", json=valid)
    assert wh.status_code == 200
    assert wh.json()["status"] == "completed"

    inv2 = client.get(f"/api/v1/invoices/{inv['id']}", headers=headers)
    assert inv2.status_code == 200
    assert inv2.json()["status"] == "paid"


def test_role_permissions_protection(client: TestClient) -> None:
    headers = _headers(client)
    from tests.helpers import bearer, create_user

    create_user(client, headers, "teacher", "teacher1")
    tok = login_activated(client, "teacher1", "User@12345", "NOOR")
    theaders = bearer(tok["access_token"])

    roles = client.get("/api/v1/users/roles", headers=headers).json()
    role_id = roles[0]["id"]

    assert client.get("/api/v1/users/permissions", headers=theaders).status_code == 403
    assert client.get(f"/api/v1/users/roles/{role_id}/permissions", headers=theaders).status_code == 403
    assert client.put(
        f"/api/v1/users/roles/{role_id}/permissions", headers=theaders, json=["students.view"]
    ).status_code == 403


def test_role_permissions_save_and_reload(client: TestClient) -> None:
    headers = _headers(client)
    roles = client.get("/api/v1/users/roles", headers=headers).json()
    role_id = next(r["id"] for r in roles if r["code"] == "registrar")

    chosen = ["students.view", "grades.view"]
    put = client.put(f"/api/v1/users/roles/{role_id}/permissions", headers=headers, json=chosen)
    assert put.status_code == 200

    got = client.get(f"/api/v1/users/roles/{role_id}/permissions", headers=headers)
    assert got.status_code == 200
    assert sorted(got.json()) == sorted(chosen)

    got2 = client.get(f"/api/v1/users/roles/{role_id}/permissions", headers=headers)
    assert sorted(got2.json()) == sorted(chosen)


def test_role_permissions_unknown_role(client: TestClient) -> None:
    headers = _headers(client)
    assert client.get("/api/v1/users/roles/999999/permissions", headers=headers).status_code == 404
    assert client.put(
        "/api/v1/users/roles/999999/permissions", headers=headers, json=["students.view"]
    ).status_code == 404
