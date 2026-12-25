from __future__ import annotations

import io
from decimal import Decimal

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.models import Enrollment, PayrollRun, Student, TermResult


def _post(client: TestClient, headers: dict, path: str, body: dict) -> dict:
    response = client.post(path, headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _setup_academic(client: TestClient, headers: dict) -> dict:
    year = _post(
        client,
        headers,
        "/api/v1/academic-years",
        {"name": "2030-2031", "start_date": "2030-09-01", "end_date": "2031-06-30", "is_active": True},
    )
    term = _post(
        client,
        headers,
        f"/api/v1/academic-years/{year['id']}/terms",
        {"name": "الفصل الأول", "seq": 1, "start_date": "2030-09-01", "end_date": "2030-12-31", "weight": 100},
    )
    level = _post(client, headers, "/api/v1/grade-levels", {"name": "الصف الأول", "seq": 1})
    section = _post(
        client,
        headers,
        "/api/v1/sections",
        {"academic_year_id": year["id"], "grade_level_id": level["id"], "name": "أ"},
    )
    return {"year": year, "term": term, "level": level, "section": section}


def _student(client: TestClient, headers: dict, name: str, section: dict) -> dict:
    student = _post(client, headers, "/api/v1/students", {"full_name": name})
    _post(
        client,
        headers,
        "/api/v1/enrollments",
        {"student_id": student["id"], "academic_year_id": section["academic_year_id"], "section_id": section["id"]},
    )
    return student


# ---------------------------------------------------------------- pagination
def test_invoice_and_journal_pagination(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    school = _setup_academic(client, headers)
    students = [_student(client, headers, f"طالب {i}", school["section"]) for i in range(3)]
    item = _post(
        client,
        headers,
        "/api/v1/fee-items",
        {"academic_year_id": school["year"]["id"], "name": "رسوم", "amount": "100"},
    )
    invoices = []
    for student in students:
        enrollment = client.get(
            f"/api/v1/students/{student['id']}", headers=headers
        ).json()["enrollments"][0]
        invoices.append(
            _post(
                client,
                headers,
                "/api/v1/invoices",
                {
                    "student_id": student["id"],
                    "enrollment_id": enrollment["id"],
                    "academic_year_id": school["year"]["id"],
                    "term_id": school["term"]["id"],
                    "issue_date": "2030-09-05",
                    "due_date": "2030-10-05",
                    "lines": [
                        {
                            "fee_item_id": item["id"],
                            "description": item["name"],
                            "quantity": 1,
                            "unit_price": "100",
                        }
                    ],
                },
            )
        )

    first = client.get(
        f"/api/v1/invoices?academic_year_id={school['year']['id']}&page=1&page_size=2",
        headers=headers,
    )
    assert first.status_code == 200, first.text
    assert len(first.json()) == 2
    assert first.headers["X-Total-Count"] == "3"
    assert first.headers["X-Page"] == "1"
    assert first.headers["X-Page-Size"] == "2"
    second = client.get(
        f"/api/v1/invoices?academic_year_id={school['year']['id']}&page=2&page_size=2",
        headers=headers,
    )
    assert len(second.json()) == 1
    assert second.headers["X-Total-Count"] == "3"

    # Two payments create two journal entries.
    for invoice in invoices[:2]:
        paid = client.post(f"/api/v1/invoices/{invoice['id']}/pay?amount=10", headers=headers)
        assert paid.status_code == 200, paid.text

    journal_page = client.get("/api/v1/journal-entries?page=1&page_size=1", headers=headers)
    assert journal_page.status_code == 200, journal_page.text
    assert len(journal_page.json()) == 1
    assert journal_page.headers["X-Total-Count"] == "2"
    journal_second = client.get("/api/v1/journal-entries?page=2&page_size=1", headers=headers)
    assert len(journal_second.json()) == 1
    assert journal_second.json()[0]["id"] != journal_page.json()[0]["id"]

    # Invalid page sizes are rejected by FastAPI validation.
    assert client.get("/api/v1/journal-entries?page_size=0", headers=headers).status_code == 422
    assert client.get("/api/v1/journal-entries?page=0", headers=headers).status_code == 422


def test_term_results_pagination(
    admin: dict, client: TestClient, db_factory: sessionmaker
) -> None:
    headers = admin["headers"]
    school = _setup_academic(client, headers)
    students = [_student(client, headers, f"طالب {i}", school["section"]) for i in range(3)]
    subject = _post(
        client, headers, "/api/v1/subjects", {"name": "رياضيات", "code": "MATH", "academic_year_id": school["year"]["id"]}
    )
    school_id = admin["user"]["school_id"]
    with db_factory() as db:
        for student in students:
            db.add(
                TermResult(
                    school_id=school_id,
                    academic_year_id=school["year"]["id"],
                    term_id=school["term"]["id"],
                    student_id=student["id"],
                    subject_id=subject["id"],
                    weighted_score=Decimal("80.00"),
                    letter="A",
                    is_pass=True,
                )
            )
        db.commit()

    page1 = client.get(
        f"/api/v1/terms/{school['term']['id']}/results?academic_year_id={school['year']['id']}&page=1&page_size=2",
        headers=headers,
    )
    assert page1.status_code == 200, page1.text
    body = page1.json()
    assert body["total"] == 3
    assert body["page"] == 1
    assert body["page_size"] == 2
    assert len(body["rows"]) == 2
    page2 = client.get(
        f"/api/v1/terms/{school['term']['id']}/results?academic_year_id={school['year']['id']}&page=2&page_size=2",
        headers=headers,
    )
    assert len(page2.json()["rows"]) == 1
    assert page2.json()["total"] == 3
    filtered = client.get(
        f"/api/v1/terms/{school['term']['id']}/results?academic_year_id={school['year']['id']}&subject_id={subject['id']}",
        headers=headers,
    ).json()
    assert filtered["total"] == 3


def test_payroll_transport_inventory_pagination(
    admin: dict, client: TestClient, db_factory: sessionmaker
) -> None:
    headers = admin["headers"]
    school = _setup_academic(client, headers)
    school_id = admin["user"]["school_id"]

    # Payroll runs: insert 3 monthly runs directly.
    with db_factory() as db:
        for month in ("2031-01", "2031-02", "2031-03"):
            db.add(PayrollRun(school_id=school_id, month=month, status="draft", total_net=0))
        db.commit()
    runs = client.get("/api/v1/hr/payroll-runs?page=1&page_size=2", headers=headers)
    assert runs.status_code == 200, runs.text
    assert len(runs.json()) == 2
    assert runs.headers["X-Total-Count"] == "3"
    assert [run["month"] for run in runs.json()] == ["2031-03", "2031-02"]
    last = client.get("/api/v1/hr/payroll-runs?page=2&page_size=2", headers=headers)
    assert [run["month"] for run in last.json()] == ["2031-01"]

    # Transport assignments.
    students = [_student(client, headers, f"طالب نقل {i}", school["section"]) for i in range(3)]
    bus = _post(client, headers, "/api/v1/transport/buses", {"name": "حافلة", "plate_no": "P-1", "capacity": 20})
    route = _post(client, headers, "/api/v1/transport/routes", {"name": "خط", "bus_id": bus["id"], "fee_amount": 50})
    for student in students:
        _post(
            client,
            headers,
            "/api/v1/transport/assignments",
            {"student_id": student["id"], "academic_year_id": school["year"]["id"], "route_id": route["id"]},
        )
    assignments = client.get("/api/v1/transport/assignments?page=1&page_size=2", headers=headers)
    assert assignments.status_code == 200, assignments.text
    assert len(assignments.json()) == 2
    assert assignments.headers["X-Total-Count"] == "3"
    assert len(client.get("/api/v1/transport/assignments?page=2&page_size=2", headers=headers).json()) == 1

    # Inventory items + movements.
    item_ids = []
    for name in ("كتاب", "دفتر", "قلم"):
        item = _post(
            client,
            headers,
            "/api/v1/inventory/items",
            {"name": name, "category": "other", "unit": "قطعة", "unit_price": 10, "reorder_level": 1},
        )
        item_ids.append(item["id"])
    items = client.get("/api/v1/inventory/items?page=1&page_size=2", headers=headers)
    assert items.status_code == 200, items.text
    assert len(items.json()) == 2
    assert items.headers["X-Total-Count"] == "3"
    assert len(client.get("/api/v1/inventory/items?page=2&page_size=2", headers=headers).json()) == 1

    for _ in range(3):
        _post(
            client,
            headers,
            "/api/v1/inventory/movements",
            {"item_id": item_ids[0], "movement_type": "in", "quantity": 1},
        )
    movements = client.get(
        f"/api/v1/inventory/movements?item_id={item_ids[0]}&page=1&page_size=2", headers=headers
    )
    assert movements.status_code == 200, movements.text
    assert len(movements.json()) == 2
    assert movements.headers["X-Total-Count"] == "3"
    assert movements.json()[0]["id"] > movements.json()[1]["id"]
    second_page = client.get(
        f"/api/v1/inventory/movements?item_id={item_ids[0]}&page=2&page_size=2", headers=headers
    )
    assert len(second_page.json()) == 1
    # Legacy limit parameter still works as page_size.
    legacy = client.get(
        f"/api/v1/inventory/movements?item_id={item_ids[0]}&limit=1", headers=headers
    )
    assert len(legacy.json()) == 1
    assert legacy.headers["X-Total-Count"] == "3"


# ---------------------------------------------------------------- report guards
def test_attendance_report_caps_date_range(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    too_wide = client.get(
        "/api/v1/reports/attendance?from_date=2025-01-01&to_date=2026-12-31", headers=headers
    )
    assert too_wide.status_code == 422
    assert "نطاق التاريخ" in too_wide.json()["detail"]

    reversed_range = client.get(
        "/api/v1/reports/attendance?from_date=2026-02-01&to_date=2026-01-01", headers=headers
    )
    assert reversed_range.status_code == 422

    # Exactly one year is allowed (365 days for 2026).
    exact = client.get(
        "/api/v1/reports/attendance?from_date=2026-01-01&to_date=2027-01-01", headers=headers
    )
    assert exact.status_code == 200, exact.text
    assert exact.json() == []

    # Export endpoints share the same guard.
    assert (
        client.get(
            "/api/v1/reports/attendance/export?from_date=2025-01-01&to_date=2026-12-31",
            headers=headers,
        ).status_code
        == 422
    )


def test_exports_cap_rows_and_write_only_xlsx(
    admin: dict, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = admin["headers"]
    school = _setup_academic(client, headers)
    students = [_student(client, headers, f"طالب رسوم {i}", school["section"]) for i in range(2)]
    item = _post(
        client,
        headers,
        "/api/v1/fee-items",
        {"academic_year_id": school["year"]["id"], "name": "رسوم", "amount": "50"},
    )
    for student in students:
        enrollment = client.get(
            f"/api/v1/students/{student['id']}", headers=headers
        ).json()["enrollments"][0]
        _post(
            client,
            headers,
            "/api/v1/invoices",
            {
                "student_id": student["id"],
                "enrollment_id": enrollment["id"],
                "academic_year_id": school["year"]["id"],
                "term_id": school["term"]["id"],
                "issue_date": "2030-09-05",
                "due_date": "2030-10-05",
                "lines": [
                    {
                        "fee_item_id": item["id"],
                        "description": item["name"],
                        "quantity": 1,
                        "unit_price": "50",
                    }
                ],
            },
        )

    settings = get_settings()
    # Sanity: normal export produces a readable workbook with header + 2 rows.
    ok = client.get(f"/api/v1/reports/fees/excel?academic_year_id={school['year']['id']}", headers=headers)
    assert ok.status_code == 200, ok.text
    wb = openpyxl.load_workbook(io.BytesIO(ok.content))
    ws = wb.active
    values = list(ws.iter_rows(values_only=True))
    assert values[0][0] == "student_no"
    assert len(values) == 3

    monkeypatch.setattr(settings, "export_max_rows", 1)
    excel = client.get(f"/api/v1/reports/fees/excel?academic_year_id={school['year']['id']}", headers=headers)
    assert excel.status_code == 422
    assert "الحد الأقصى" in excel.json()["detail"]
    pdf = client.get(f"/api/v1/reports/fees/pdf?academic_year_id={school['year']['id']}", headers=headers)
    assert pdf.status_code == 422
    # CSV streaming export is not subject to the in-memory workbook cap.
    csv_response = client.get(
        f"/api/v1/reports/fees/export?academic_year_id={school['year']['id']}", headers=headers
    )
    assert csv_response.status_code == 200, csv_response.text
    assert csv_response.content.decode("utf-8-sig").startswith("student_no,full_name")
    assert len(csv_response.content.decode("utf-8-sig").strip().splitlines()) == 3


# ---------------------------------------------------------------- streaming import
def _csv_file(text: str, name: str = "students.csv"):
    return {"file": (name, io.BytesIO(text.encode("utf-8-sig")), "text/csv")}


def test_student_import_rejects_xls_unknown_oversize_and_too_many_rows(
    admin: dict, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = admin["headers"]
    xls = client.post(
        "/api/v1/students/import",
        headers=headers,
        files={"file": ("students.xls", io.BytesIO(b"legacy"), "application/vnd.ms-excel")},
    )
    assert xls.status_code == 415
    assert "xlsx" in xls.json()["detail"]

    unknown = client.post(
        "/api/v1/students/import",
        headers=headers,
        files={"file": ("students.pdf", io.BytesIO(b"%PDF"), "application/pdf")},
    )
    assert unknown.status_code == 415

    settings = get_settings()
    monkeypatch.setattr(settings, "import_max_bytes", 20)
    too_big = client.post(
        "/api/v1/students/import",
        headers=headers,
        files=_csv_file("student_no,full_name\nS1,Ahmed\nS2,Sara\n"),
    )
    assert too_big.status_code == 413

    monkeypatch.setattr(settings, "import_max_bytes", 5 * 1024 * 1024)
    monkeypatch.setattr(settings, "import_max_rows", 2)
    too_many = client.post(
        "/api/v1/students/import",
        headers=headers,
        files=_csv_file("student_no,full_name\nS1,A\nS2,B\nS3,C\n"),
    )
    assert too_many.status_code == 422
    assert "الصفوف" in too_many.json()["detail"]
    # The rejected import is rolled back and not audited.
    listed = client.get("/api/v1/students", headers=headers).json()
    assert listed["total"] == 0
    logs = client.get("/api/v1/audit-logs?action=import", headers=headers).json()
    assert logs == []


def test_student_import_xlsx_batches_and_audits(
    admin: dict, client: TestClient, db_factory: sessionmaker
) -> None:
    headers = admin["headers"]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["student_no", "full_name", "birth_date", "gender", "status"])
    ws.append(["X001", "طالب إكسل", "2012-05-01", "male", "active"])
    ws.append(["", "طالبة إكسل", None, "female", "active"])
    buf = io.BytesIO()
    wb.save(buf)
    response = client.post(
        "/api/v1/students/import",
        headers=headers,
        files={
            "file": (
                "students.xlsx",
                io.BytesIO(buf.getvalue()),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"created": 2, "skipped": 0, "errors": []}

    logs = client.get("/api/v1/audit-logs?action=import", headers=headers).json()
    assert len(logs) == 1
    assert logs[0]["entity"] == "student"
    assert logs[0]["after"]["created"] == 2
    assert logs[0]["after"]["filename"] == "students.xlsx"

    # More than one processing batch: 505 generated admission numbers.
    lines = ["student_no,full_name"] + [f",طالب {i}" for i in range(505)]
    bulk = client.post("/api/v1/students/import", headers=headers, files=_csv_file("\n".join(lines) + "\n"))
    assert bulk.status_code == 200, bulk.text
    assert bulk.json()["created"] == 505
    assert bulk.json()["skipped"] == 0
    with db_factory() as db:
        count = db.scalar(select(func.count()).select_from(Student)) or 0
        distinct_numbers = db.scalar(select(func.count(func.distinct(Student.student_no)))) or 0
    assert count == 507
    assert distinct_numbers == 507


# ---------------------------------------------------------------- bulk batching
def test_bulk_from_plan_creates_more_than_one_chunk(
    admin: dict, client: TestClient, db_factory: sessionmaker
) -> None:
    headers = admin["headers"]
    school = _setup_academic(client, headers)
    school_id = admin["user"]["school_id"]
    with db_factory() as db:
        students = [
            Student(school_id=school_id, student_no=f"B{i:04d}", full_name=f"طالب جماعي {i}", status="active")
            for i in range(505)
        ]
        db.add_all(students)
        db.flush()
        db.add_all(
            [
                Enrollment(
                    school_id=school_id,
                    student_id=student.id,
                    academic_year_id=school["year"]["id"],
                    section_id=school["section"]["id"],
                    status="active",
                )
                for student in students
            ]
        )
        db.commit()
    item = _post(
        client,
        headers,
        "/api/v1/fee-items",
        {"academic_year_id": school["year"]["id"], "name": "رسوم جماعية", "amount": "75"},
    )
    plan = _post(
        client,
        headers,
        "/api/v1/fee-plans",
        {
            "academic_year_id": school["year"]["id"],
            "name": "خطة الكل",
            "items": [{"fee_item_id": item["id"], "quantity": 1}],
        },
    )
    response = client.post(
        f"/api/v1/invoices/bulk-from-plan?academic_year_id={school['year']['id']}&term_id={school['term']['id']}&fee_plan_id={plan['id']}",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] == 505
    assert body["skipped"] == 0
    assert body["errors"] == []

    first_page = client.get(
        f"/api/v1/invoices?academic_year_id={school['year']['id']}&page=1&page_size=500",
        headers=headers,
    )
    assert first_page.status_code == 200, first_page.text
    assert first_page.headers["X-Total-Count"] == "505"
    numbers = {row["number"] for row in first_page.json()}
    rest = client.get(
        f"/api/v1/invoices?academic_year_id={school['year']['id']}&page=2&page_size=500",
        headers=headers,
    ).json()
    numbers.update(row["number"] for row in rest)
    assert len(numbers) == 505
    assert len({number.rsplit("-", 1)[1] for number in numbers}) == 505

    # Re-running skips everyone without creating duplicates.
    again = client.post(
        f"/api/v1/invoices/bulk-from-plan?academic_year_id={school['year']['id']}&term_id={school['term']['id']}&fee_plan_id={plan['id']}",
        headers=headers,
    )
    assert again.status_code == 200
    assert again.json()["created"] == 0
    assert again.json()["skipped"] == 505

