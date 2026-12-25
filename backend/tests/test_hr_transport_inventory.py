from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.helpers import bearer, create_user, login_activated


def _staff(client: TestClient, headers: dict) -> dict:
    response = client.post(
        "/api/v1/staff",
        headers=headers,
        json={
            "full_name": "موظف الرواتب",
            "employee_no": "EMP-1",
            "job_title": "أخصائي",
            "base_salary": 1000,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _payroll_setup(client: TestClient, headers: dict) -> dict:
    """موظف براتب 1000 ومسير ثابت مع سطر واحد."""
    staff = _staff(client, headers)
    updated_staff = client.patch(
        f"/api/v1/staff/{staff['id']}", headers=headers, json={"base_salary": 1000}
    )
    assert updated_staff.status_code == 200, updated_staff.text
    run = client.post("/api/v1/hr/payroll-runs", headers=headers, json={"month": "2026-12"})
    assert run.status_code == 201, run.text
    run_id = run.json()["id"]
    item = run.json()["items"][0]
    assert float(item["net"]) == 1000, item
    return {"staff": staff, "run_id": run_id, "item": item}


def test_payroll_run_approve_creates_balanced_journal(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    # كل اختبار يبدأ بمدرسة جديدة، لذا نستخدم مدرسة اختبار مستقلة
    data = _payroll_setup(client, headers)
    run_id, item = data["run_id"], data["item"]

    updated = client.patch(
        f"/api/v1/hr/payroll-runs/{run_id}/items/{item['id']}",
        headers=headers,
        json={"base_salary": 5000, "deductions": 500},
    )
    assert updated.status_code == 200, updated.text
    assert float(updated.json()["net"]) == 4500

    listed = client.get("/api/v1/hr/payroll-runs", headers=headers).json()
    row = next(r for r in listed if r["id"] == run_id)
    assert float(row["total_net"]) == 4500
    detail = client.get(f"/api/v1/hr/payroll-runs/{run_id}", headers=headers).json()
    assert float(detail["total_net"]) == 4500

    approved = client.post(f"/api/v1/hr/payroll-runs/{run_id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    approved_run = approved.json()
    assert approved_run["status"] == "approved"
    assert float(approved_run["total_net"]) == 4500
    journal_id = approved_run["journal_entry_id"]
    assert journal_id is not None

    journals = client.get("/api/v1/journal-entries", headers=headers)
    assert journals.status_code == 200, journals.text
    entry = next(item for item in journals.json() if item["id"] == journal_id)
    assert float(entry["total_debit"]) == float(entry["total_credit"]) == 4500
    assert entry["kind"] == "payroll"
    assert {line["account_code"] for line in entry["lines"]} == {"5000", "1000"}

    # الموافقة مرة أخرى تُرفض
    again = client.post(f"/api/v1/hr/payroll-runs/{run_id}/approve", headers=headers)
    assert again.status_code == 409


def test_payroll_rejects_deductions_above_base(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    data = _payroll_setup(client, headers)
    rejected = client.patch(
        f"/api/v1/hr/payroll-runs/{data['run_id']}/items/{data['item']['id']}",
        headers=headers,
        json={"deductions": 5000},
    )
    assert rejected.status_code == 422


def test_payroll_requires_permission(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    create_user(client, headers, "teacher", "payroll_teacher")
    teacher_headers = bearer(login_activated(client, "payroll_teacher", "User@12345")["access_token"])

    # المعلم لا يرى المسيرات ولا يستطيع إنشاء أو تعديلها
    assert client.get("/api/v1/hr/payroll-runs", headers=teacher_headers).status_code == 403
    assert client.post("/api/v1/hr/payroll-runs", headers=teacher_headers, json={"month": "2026-12"}).status_code == 403


def test_staff_attendance_save_and_list(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    staff = _staff(client, headers)

    saved = client.put(
        "/api/v1/hr/attendance",
        headers=headers,
        json={
            "attendance_date": "2026-12-01",
            "records": [{"staff_id": staff["id"], "status": "present"}],
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["saved"] == 1

    sheet = client.get("/api/v1/hr/attendance?attendance_date=2026-12-01", headers=headers)
    assert sheet.status_code == 200
    row = next(item for item in sheet.json()["items"] if item["staff_id"] == staff["id"])
    assert row["status"] == "present"

    # إعادة الحفظ تحدّث بدل أن تضيف سطرًا جديدًا
    client.put(
        "/api/v1/hr/attendance",
        headers=headers,
        json={
            "attendance_date": "2026-12-01",
            "records": [{"staff_id": staff["id"], "status": "absent"}],
        },
    )
    second = client.get("/api/v1/hr/attendance?attendance_date=2026-12-01", headers=headers).json()
    rows = [item for item in second["items"] if item["staff_id"] == staff["id"]]
    assert len(rows) == 1
    assert rows[0]["status"] == "absent"


def test_leave_flow_and_decision(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    staff = _staff(client, headers)

    created = client.post(
        "/api/v1/hr/leaves",
        headers=headers,
        json={
            "staff_id": staff["id"],
            "leave_type": "annual",
            "start_date": "2026-12-05",
            "end_date": "2026-12-07",
            "reason": "إجازة سنوية",
        },
    )
    assert created.status_code == 201, created.text
    leave = created.json()
    assert leave["status"] == "pending"

    decided = client.patch(
        f"/api/v1/hr/leaves/{leave['id']}",
        headers=headers,
        json={"status": "approved", "decision_note": "موافق"},
    )
    assert decided.status_code == 200
    assert decided.json()["status"] == "approved"
    assert decided.json()["decision_note"] == "موافق"

    # البت الثاني مرفوض
    again = client.patch(
        f"/api/v1/hr/leaves/{leave['id']}", headers=headers, json={"status": "rejected"}
    )
    assert again.status_code == 409

    # توجد إجازة متداخلة تُرفض عند إنشاء طلب جديد
    overlap = client.post(
        "/api/v1/hr/leaves",
        headers=headers,
        json={
            "staff_id": staff["id"],
            "leave_type": "sick",
            "start_date": "2026-12-06",
            "end_date": "2026-12-08",
        },
    )
    assert overlap.status_code == 409


def test_transport_full_flow(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    student = client.post(
        "/api/v1/students", headers=headers, json={"full_name": "طالب النقل"}
    ).json()
    year = client.post(
        "/api/v1/academic-years",
        headers=headers,
        json={
            "name": "2027-2028",
            "start_date": "2027-09-01",
            "end_date": "2028-06-30",
            "is_active": True,
        },
    ).json()
    level = client.post(
        "/api/v1/grade-levels",
        headers=headers,
        json={"name": "الصف الأول", "seq": 1},
    ).json()
    section = client.post(
        "/api/v1/sections",
        headers=headers,
        json={
            "academic_year_id": year["id"],
            "grade_level_id": level["id"],
            "name": "أ",
        },
    )
    assert section.status_code == 201, section.text
    section = section.json()
    enrollment = client.post(
        "/api/v1/enrollments",
        headers=headers,
        json={"student_id": student["id"], "academic_year_id": year["id"], "section_id": section["id"]},
    )
    assert enrollment.status_code == 201, enrollment.text
    assert "id" in enrollment.json()

    bus = client.post(
        "/api/v1/transport/buses",
        headers=headers,
        json={"name": "حافلة 1", "plate_no": "ABC-1", "capacity": 40},
    )
    assert bus.status_code == 201, bus.text
    bus_id = bus.json()["id"]
    route = client.post(
        "/api/v1/transport/routes",
        headers=headers,
        json={"name": "خط 1", "bus_id": bus_id, "fee_amount": 50},
    )
    assert route.status_code == 201, route.text
    route_id = route.json()["id"]
    stop = client.post(
        f"/api/v1/transport/routes/{route_id}/stops",
        headers=headers,
        json={"name": "المدارس", "seq": 1},
    )
    assert stop.status_code == 201, stop.text
    stop_id = stop.json()["id"]

    assignment = client.post(
        "/api/v1/transport/assignments",
        headers=headers,
        json={
            "student_id": student["id"],
            "academic_year_id": year["id"],
            "route_id": route_id,
            "stop_id": stop_id,
        },
    )
    assert assignment.status_code == 201, assignment.text

    listed = client.get("/api/v1/transport/assignments", headers=headers).json()
    assert len(listed) == 1
    assert listed[0]["route_name"] == "خط 1"
    assert listed[0]["stop_name"] == "المدارس"

    # تسجيل الطالب مرة أخرى يُرفض
    duplicate = client.post(
        "/api/v1/transport/assignments",
        headers=headers,
        json={
            "student_id": student["id"],
            "academic_year_id": year["id"],
            "route_id": route_id,
        },
    )
    assert duplicate.status_code == 409

    # خط مسجل عليه طلاب لا يُحذف
    assert client.delete(f"/api/v1/transport/routes/{route_id}", headers=headers).status_code == 409
    assert client.delete(f"/api/v1/transport/stops/{stop_id}", headers=headers).status_code == 409

    removed = client.delete(f"/api/v1/transport/assignments/{assignment.json()['id']}", headers=headers)
    assert removed.status_code == 200
    assert client.get("/api/v1/transport/assignments", headers=headers).json() == []


def test_inventory_movements_and_stock_guard(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    item = client.post(
        "/api/v1/inventory/items",
        headers=headers,
        json={"name": "كتاب", "category": "book", "unit": "قطعة", "unit_price": 10, "reorder_level": 2},
    )
    assert item.status_code == 201, item.text
    item_id = item.json()["id"]

    inflow = client.post(
        "/api/v1/inventory/movements",
        headers=headers,
        json={"item_id": item_id, "movement_type": "in", "quantity": 5, "reason": "استلام"},
    )
    assert inflow.status_code == 201, inflow.text
    assert inflow.json()["stock_qty"] == 5

    # الصرف فوق الرصيد مرفوض
    over = client.post(
        "/api/v1/inventory/movements",
        headers=headers,
        json={"item_id": item_id, "movement_type": "out", "quantity": 99},
    )
    assert over.status_code == 422
    assert "الرصيد" in over.json()["detail"]

    student = client.post("/api/v1/students", headers=headers, json={"full_name": "طالب المخزون"}).json()
    outflow = client.post(
        "/api/v1/inventory/movements",
        headers=headers,
        json={"item_id": item_id, "movement_type": "out", "quantity": 2, "student_id": student["id"]},
    )
    assert outflow.status_code == 201, outflow.text
    assert outflow.json()["stock_qty"] == 3
    assert outflow.json()["student_id"] == student["id"]

    movements = client.get(f"/api/v1/inventory/movements?item_id={item_id}", headers=headers).json()
    assert len(movements) == 2
    assert movements[0]["stock_qty"] == 3

    # تعديل الصنف يعمل
    patched = client.patch(
        f"/api/v1/inventory/items/{item_id}", headers=headers, json={"reorder_level": 4}
    )
    assert patched.status_code == 200
    assert patched.json()["reorder_level"] == 4


def test_reports_and_csv_exports(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    dashboard = client.get("/api/v1/reports/dashboard", headers=headers)
    assert dashboard.status_code == 200, dashboard.text
    body = dashboard.json()
    for key in ("students_total", "staff_total", "sections_total", "attendance_today", "fees"):
        assert key in body

    # نُنشئ سنة وفصلًا لأن التصدير يتحقق من وجودهما
    year = client.post(
        "/api/v1/academic-years",
        headers=headers,
        json={
            "name": "2026-2027",
            "start_date": "2026-09-01",
            "end_date": "2027-06-30",
            "is_active": True,
        },
    )
    assert year.status_code == 201, year.text
    year_id = year.json()["id"]
    term = client.post(
        f"/api/v1/academic-years/{year_id}/terms",
        headers=headers,
        json={"name": "الفصل الأول", "start_date": "2026-09-01", "end_date": "2027-01-15"},
    )
    assert term.status_code == 201, term.text
    term_id = term.json()["id"]

    for path in (
        "/api/v1/reports/attendance/export?from_date=2026-01-01&to_date=2026-12-31",
        f"/api/v1/reports/fees/export?academic_year_id={year_id}",
        f"/api/v1/reports/results/export?term_id={term_id}",
    ):
        response = client.get(path, headers=headers)
        assert response.status_code == 200, (path, response.text)
        assert response.headers["content-type"].startswith("text/csv")
        # مفتاح UTF-8 BOM ليظهر النص العربي في Excel
        assert response.content.startswith(b"\xef\xbb\xbf")


def test_notifications_mark_read_and_permission(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    created = client.post(
        "/api/v1/notifications",
        headers=headers,
        json={"user_id": 1, "title": "اختبار", "body": "نص", "category": "general"},
    )
    assert created.status_code == 201, created.text
    notification_id = created.json()["id"]

    unread = client.get("/api/v1/notifications/unread-count", headers=headers).json()
    assert unread["unread"] >= 1

    marked = client.post(f"/api/v1/notifications/{notification_id}/read", headers=headers)
    assert marked.status_code == 200
    assert marked.json()["is_read"] is True

    all_read = client.post("/api/v1/notifications/read-all", headers=headers)
    assert all_read.status_code == 200

    create_user(client, headers, "teacher", "notify_teacher")
    teacher_headers = bearer(login_activated(client, "notify_teacher", "User@12345")["access_token"])
    assert client.get("/api/v1/notifications", headers=teacher_headers).status_code == 200
    forbidden = client.post(
        "/api/v1/notifications",
        headers=teacher_headers,
        json={"user_id": 1, "title": "محاولة"},
    )
    assert forbidden.status_code == 403


@pytest.mark.parametrize("status_code", [401])
def test_new_routers_require_authentication(status_code: int, client: TestClient) -> None:
    for path in (
        "/api/v1/hr/leaves",
        "/api/v1/transport/buses",
        "/api/v1/inventory/items",
        "/api/v1/reports/dashboard",
        "/api/v1/notifications",
        "/api/v1/portal/me",
    ):
        assert client.get(path).status_code == status_code, path
