from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.helpers import bearer, login_activated


def _post(client: TestClient, headers: dict, path: str, body: dict) -> dict:
    response = client.post(path, headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _setup(client: TestClient, headers: dict) -> dict:
    year = _post(
        client,
        headers,
        "/api/v1/academic-years",
        {"name": "2032-2033", "start_date": "2032-09-01", "end_date": "2033-06-30", "is_active": True},
    )
    term = _post(
        client,
        headers,
        f"/api/v1/academic-years/{year['id']}/terms",
        {"name": "الفصل الأول", "seq": 1, "start_date": "2032-09-01", "end_date": "2032-12-31", "weight": 100},
    )
    level = _post(client, headers, "/api/v1/grade-levels", {"name": "صف البوابة", "seq": 1})
    section = _post(
        client,
        headers,
        "/api/v1/sections",
        {"academic_year_id": year["id"], "grade_level_id": level["id"], "name": "أ"},
    )
    subject = _post(client, headers, "/api/v1/subjects", {"name": "رياضيات", "code": "MATH"})
    student = _post(client, headers, "/api/v1/students", {"full_name": "طالب البوابة"})
    _post(
        client,
        headers,
        "/api/v1/enrollments",
        {"student_id": student["id"], "academic_year_id": year["id"], "section_id": section["id"]},
    )
    guardian = _post(client, headers, "/api/v1/guardians", {"full_name": "ولي أمر البوابة", "phone": "051"})
    link = client.post(
        f"/api/v1/students/{student['id']}/guardians",
        headers=headers,
        json={"guardian_id": guardian["id"], "relation": "father", "is_primary": True},
    )
    assert link.status_code == 201, link.text
    account = client.post(
        f"/api/v1/guardians/{guardian['id']}/portal-account",
        headers=headers,
        json={"username": "portal_parent", "password": "Parent@12345"},
    )
    assert account.status_code == 201, account.text

    fee_item = _post(
        client,
        headers,
        "/api/v1/fee-items",
        {"academic_year_id": year["id"], "name": "رسوم البوابة", "amount": "100.00"},
    )
    invoice = _post(
        client,
        headers,
        "/api/v1/invoices",
        {
            "student_id": student["id"],
            "enrollment_id": link.json().get("enrollment_id") or _enrollment_id(client, headers, student["id"]),
            "academic_year_id": year["id"],
            "term_id": term["id"],
            "issue_date": "2032-09-01",
            "due_date": "2032-09-10",
            "lines": [
                {"fee_item_id": fee_item["id"], "description": "رسوم", "quantity": 1, "unit_price": "100.00"}
            ],
        },
    )
    tokens = login_activated(client, "portal_parent", "Parent@12345", "NOOR")
    return {
        "year": year,
        "term": term,
        "subject": subject,
        "student": student,
        "invoice": invoice,
        "portal_headers": bearer(tokens["access_token"]),
    }


def _enrollment_id(client: TestClient, headers: dict, student_id: int) -> int:
    response = client.get(f"/api/v1/students/{student_id}", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    enrollments = data.get("enrollments") or []
    assert enrollments, data
    return enrollments[0]["id"]


def test_portal_me_grades_attendance_and_invoices(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    data = _setup(client, headers)
    portal = data["portal_headers"]
    student_id = data["student"]["id"]

    me = client.get("/api/v1/portal/me", headers=portal)
    assert me.status_code == 200, me.text
    assert [c["student_id"] for c in me.json()["children"]] == [student_id]
    assert me.json()["online_payment_enabled"] is True

    grades = client.get(
        f"/api/v1/portal/students/{student_id}/grades",
        headers=portal,
        params={"term_id": data["term"]["id"]},
    )
    assert grades.status_code == 200, grades.text
    assert grades.json()["rows"] == []

    attendance = client.get(
        f"/api/v1/portal/students/{student_id}/attendance",
        headers=portal,
        params={"from_date": "2032-09-01", "to_date": "2032-09-30"},
    )
    assert attendance.status_code == 200, attendance.text
    body = attendance.json()
    assert body["total"] == 0
    assert body["present"] == 0

    reversed_range = client.get(
        f"/api/v1/portal/students/{student_id}/attendance",
        headers=portal,
        params={"from_date": "2032-10-01", "to_date": "2032-09-01"},
    )
    assert reversed_range.status_code == 422

    invoices = client.get(
        f"/api/v1/portal/students/{student_id}/invoices",
        headers=portal,
        params={"academic_year_id": data["year"]["id"]},
    )
    assert invoices.status_code == 200, invoices.text
    rows = invoices.json()["rows"]
    assert len(rows) == 1
    assert rows[0]["id"] == data["invoice"]["id"]
    assert rows[0]["total"] == "100.00"
    assert rows[0]["paid_total"] == "0.00"

    # A student not linked to the portal account is hidden (404).
    other = _post(client, headers, "/api/v1/students", {"full_name": "طالب آخر"})
    denied = client.get(f"/api/v1/portal/students/{other['id']}/invoices", headers=portal)
    assert denied.status_code == 404

    # Unknown term is 404.
    bad_term = client.get(
        f"/api/v1/portal/students/{student_id}/grades",
        headers=portal,
        params={"term_id": 999999},
    )
    assert bad_term.status_code == 404


def test_portal_mock_payment_completion(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    data = _setup(client, headers)
    portal = data["portal_headers"]
    invoice_id = data["invoice"]["id"]

    pay = client.post(f"/api/v1/portal/invoices/{invoice_id}/pay-online", headers=portal)
    assert pay.status_code == 200, pay.text
    ref = pay.json()["provider_ref"]

    # The mock completion is only for the user who started the payment (here the guardian).
    assert client.post(f"/api/v1/portal/payments/{ref}/mock-complete", headers=headers).status_code == 404

    done = client.post(f"/api/v1/portal/payments/{ref}/mock-complete", headers=portal)
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "completed"

    # Repeating the completion is safe (idempotent).
    again = client.post(f"/api/v1/portal/payments/{ref}/mock-complete", headers=portal)
    assert again.status_code == 200
    assert again.json()["status"] == "completed"

    invoices = client.get(
        f"/api/v1/portal/students/{data['student']['id']}/invoices",
        headers=portal,
        params={"academic_year_id": data["year"]["id"]},
    )
    assert invoices.status_code == 200, invoices.text
    row = invoices.json()["rows"][0]
    assert row["status"] == "paid"
    assert row["paid_total"] == "100.00"


def test_portal_online_payment_disabled_in_production(
    admin: dict, client: TestClient, monkeypatch
) -> None:
    headers = admin["headers"]
    data = _setup(client, headers)
    portal = data["portal_headers"]
    monkeypatch.setattr(get_settings(), "environment", "production")

    pay = client.post(f"/api/v1/portal/invoices/{data['invoice']['id']}/pay-online", headers=portal)
    assert pay.status_code == 503

    me = client.get("/api/v1/portal/me", headers=portal)
    assert me.status_code == 200
    assert me.json()["online_payment_enabled"] is False


def test_report_excel_pdf_and_report_card(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    data = _setup(client, headers)
    year_id = data["year"]["id"]
    term_id = data["term"]["id"]
    student_id = data["student"]["id"]

    attendance_excel = client.get(
        "/api/v1/reports/attendance/excel?from_date=2032-09-01&to_date=2032-09-30",
        headers=headers,
    )
    assert attendance_excel.status_code == 200, attendance_excel.text
    assert attendance_excel.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument"
    )

    attendance_pdf = client.get(
        "/api/v1/reports/attendance/pdf?from_date=2032-09-01&to_date=2032-09-30",
        headers=headers,
    )
    assert attendance_pdf.status_code == 200, attendance_pdf.text
    assert attendance_pdf.headers["content-type"].startswith("application/pdf")
    assert attendance_pdf.content.startswith(b"%PDF")

    fees_excel = client.get(f"/api/v1/reports/fees/excel?academic_year_id={year_id}", headers=headers)
    assert fees_excel.status_code == 200, fees_excel.text
    fees_pdf = client.get(f"/api/v1/reports/fees/pdf?academic_year_id={year_id}", headers=headers)
    assert fees_pdf.status_code == 200, fees_pdf.text
    assert fees_pdf.content.startswith(b"%PDF")

    results = client.get(f"/api/v1/reports/results?term_id={term_id}", headers=headers)
    assert results.status_code == 200, results.text
    results_excel = client.get(f"/api/v1/reports/results/excel?term_id={term_id}", headers=headers)
    assert results_excel.status_code == 200, results_excel.text
    results_pdf = client.get(f"/api/v1/reports/results/pdf?term_id={term_id}", headers=headers)
    assert results_pdf.status_code == 200, results_pdf.text
    assert results_pdf.content.startswith(b"%PDF")

    card = client.get(
        f"/api/v1/reports/report-card/pdf?student_id={student_id}&term_id={term_id}",
        headers=headers,
    )
    assert card.status_code == 200, card.text
    assert card.headers["content-type"].startswith("application/pdf")
    assert card.content.startswith(b"%PDF")

    missing_card = client.get(
        "/api/v1/reports/report-card/pdf?student_id=999999&term_id=" + str(term_id),
        headers=headers,
    )
    assert missing_card.status_code == 404

    teacher_headers = bearer(
        login_activated(
            client,
            _create_teacher(client, headers),
            "User@12345",
        )["access_token"]
    )
    # Teachers lack reports.view, so report exports are forbidden.
    assert client.get("/api/v1/reports/fees/excel?academic_year_id=1", headers=teacher_headers).status_code == 403


def _create_teacher(client: TestClient, headers: dict) -> str:
    from tests.helpers import create_user

    create_user(client, headers, "teacher", "report_teacher")
    return "report_teacher"
