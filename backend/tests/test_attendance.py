import pytest
from fastapi.testclient import TestClient

from tests.helpers import bearer, create_user, login_activated


def _post(client: TestClient, headers: dict, path: str, body: dict) -> dict:
    response = client.post(path, headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture()
def classroom(admin: dict, client: TestClient) -> dict:
    """قسم به طالبان مسجلان."""
    headers = admin["headers"]
    year = _post(
        client,
        headers,
        "/api/v1/academic-years",
        {
            "name": "2026-2027",
            "start_date": "2026-09-01",
            "end_date": "2027-06-30",
            "is_active": True,
        },
    )
    level = _post(client, headers, "/api/v1/grade-levels", {"name": "الصف الأول", "seq": 1})
    section = _post(
        client,
        headers,
        "/api/v1/sections",
        {"academic_year_id": year["id"], "grade_level_id": level["id"], "name": "أ"},
    )
    students = []
    for name in ("أحمد علي", "سارة محمد"):
        student = _post(client, headers, "/api/v1/students", {"full_name": name})
        client.post(
            "/api/v1/enrollments",
            headers=headers,
            json={
                "student_id": student["id"],
                "academic_year_id": year["id"],
                "section_id": section["id"],
            },
        )
        students.append(student)
    return {"year": year, "level": level, "section": section, "students": students}


def test_sheet_lists_enrolled_students_without_records(admin: dict, client: TestClient, classroom: dict) -> None:
    headers = admin["headers"]
    sheet = client.get(
        f"/api/v1/attendance?section_id={classroom['section']['id']}&attendance_date=2026-10-05&period_no=0",
        headers=headers,
    )
    assert sheet.status_code == 200, sheet.text
    body = sheet.json()
    assert len(body["items"]) == 2
    assert all(item["status"] is None for item in body["items"])
    assert {item["student_id"] for item in body["items"]} == {s["id"] for s in classroom["students"]}


def test_save_attendance_upserts_and_shows_in_sheet(admin: dict, client: TestClient, classroom: dict) -> None:
    headers = admin["headers"]
    section_id = classroom["section"]["id"]
    first, second = classroom["students"]

    saved = client.put(
        "/api/v1/attendance",
        headers=headers,
        json={
            "section_id": section_id,
            "attendance_date": "2026-10-05",
            "period_no": 0,
            "records": [
                {"student_id": first["id"], "status": "present"},
                {"student_id": second["id"], "status": "absent", "reason": "مرض"},
            ],
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["saved"] == 2

    sheet = client.get(
        f"/api/v1/attendance?section_id={section_id}&attendance_date=2026-10-05&period_no=0",
        headers=headers,
    ).json()
    statuses = {item["student_id"]: item for item in sheet["items"]}
    assert statuses[first["id"]]["status"] == "present"
    assert statuses[second["id"]]["status"] == "absent"
    assert statuses[second["id"]]["reason"] == "مرض"

    # الحفظ مرة أخرى يحدّث السجل نفسه ولا يكرره
    resave = client.put(
        "/api/v1/attendance",
        headers=headers,
        json={
            "section_id": section_id,
            "attendance_date": "2026-10-05",
            "period_no": 0,
            "records": [
                {"student_id": first["id"], "status": "late"},
                {"student_id": second["id"], "status": "present"},
            ],
        },
    )
    assert resave.status_code == 200
    sheet = client.get(
        f"/api/v1/attendance?section_id={section_id}&attendance_date=2026-10-05&period_no=0",
        headers=headers,
    ).json()
    statuses = {item["student_id"]: item for item in sheet["items"]}
    assert statuses[first["id"]]["status"] == "late"
    assert statuses[second["id"]]["status"] == "present"
    assert statuses[second["id"]]["reason"] is None

    # حصة مختلفة عن الحضور اليومي لا تتداخل معه
    period_sheet = client.get(
        f"/api/v1/attendance?section_id={section_id}&attendance_date=2026-10-05&period_no=2",
        headers=headers,
    ).json()
    assert all(item["status"] is None for item in period_sheet["items"])


def test_save_rejects_unknown_student_and_future_date(
    admin: dict, client: TestClient, classroom: dict
) -> None:
    headers = admin["headers"]
    section_id = classroom["section"]["id"]

    unknown = client.put(
        "/api/v1/attendance",
        headers=headers,
        json={
            "section_id": section_id,
            "attendance_date": "2026-10-05",
            "period_no": 0,
            "records": [{"student_id": 999999, "status": "present"}],
        },
    )
    assert unknown.status_code == 422

    not_enrolled = _post(client, headers, "/api/v1/students", {"full_name": "طالب غير مسجل"})
    wrong_student = client.put(
        "/api/v1/attendance",
        headers=headers,
        json={
            "section_id": section_id,
            "attendance_date": "2026-10-05",
            "period_no": 0,
            "records": [{"student_id": not_enrolled["id"], "status": "present"}],
        },
    )
    assert wrong_student.status_code == 422

    future = client.put(
        "/api/v1/attendance",
        headers=headers,
        json={
            "section_id": section_id,
            "attendance_date": "2099-01-01",
            "period_no": 0,
            "records": [{"student_id": classroom["students"][0]["id"], "status": "present"}],
        },
    )
    assert future.status_code == 422

    bad_status = client.put(
        "/api/v1/attendance",
        headers=headers,
        json={
            "section_id": section_id,
            "attendance_date": "2026-10-05",
            "period_no": 0,
            "records": [{"student_id": classroom["students"][0]["id"], "status": "unknown"}],
        },
    )
    assert bad_status.status_code == 422


def test_attendance_summary_counts(admin: dict, client: TestClient, classroom: dict) -> None:
    headers = admin["headers"]
    section_id = classroom["section"]["id"]
    first, second = classroom["students"]

    for day, (status_first, status_second) in (
        ("2026-10-05", ("present", "absent")),
        ("2026-10-06", ("late", "present")),
        ("2026-10-07", ("excused", "present")),
    ):
        response = client.put(
            "/api/v1/attendance",
            headers=headers,
            json={
                "section_id": section_id,
                "attendance_date": day,
                "period_no": 0,
                "records": [
                    {"student_id": first["id"], "status": status_first},
                    {"student_id": second["id"], "status": status_second},
                ],
            },
        )
        assert response.status_code == 200, response.text

    summary = client.get(
        f"/api/v1/attendance/summary?section_id={section_id}&from_date=2026-10-01&to_date=2026-10-31&period_no=0",
        headers=headers,
    )
    assert summary.status_code == 200, summary.text
    rows = {row["student_id"]: row for row in summary.json()}
    assert rows[first["id"]]["present"] == 1
    assert rows[first["id"]]["late"] == 1
    assert rows[first["id"]]["excused"] == 1
    assert rows[first["id"]]["absent"] == 0
    assert rows[first["id"]]["total"] == 3
    assert rows[second["id"]]["present"] == 2
    assert rows[second["id"]]["absent"] == 1
    assert rows[second["id"]]["total"] == 3

    bad_range = client.get(
        f"/api/v1/attendance/summary?section_id={section_id}&from_date=2026-10-31&to_date=2026-10-01",
        headers=headers,
    )
    assert bad_range.status_code == 422


def test_attendance_permissions(admin: dict, client: TestClient, classroom: dict) -> None:
    headers = admin["headers"]
    section_id = classroom["section"]["id"]
    student_id = classroom["students"][0]["id"]

    # المعلم يرى ويسجل الحضور
    create_user(client, headers, "teacher", "attendance_teacher")
    teacher = login_activated(client, "attendance_teacher", "User@12345")
    teacher_headers = bearer(teacher["access_token"])
    assert client.get(
        f"/api/v1/attendance?section_id={section_id}&attendance_date=2026-10-05",
        headers=teacher_headers,
    ).status_code == 200
    teacher_save = client.put(
        "/api/v1/attendance",
        headers=teacher_headers,
        json={
            "section_id": section_id,
            "attendance_date": "2026-10-05",
            "period_no": 0,
            "records": [{"student_id": student_id, "status": "present"}],
        },
    )
    assert teacher_save.status_code == 200, teacher_save.text

    # المحاسب لا يملك صلاحية الحضور
    create_user(client, headers, "accountant", "attendance_accountant")
    accountant = login_activated(client, "attendance_accountant", "User@12345")
    accountant_headers = bearer(accountant["access_token"])
    assert client.get(
        f"/api/v1/attendance?section_id={section_id}&attendance_date=2026-10-05",
        headers=accountant_headers,
    ).status_code == 403
    assert client.put(
        "/api/v1/attendance",
        headers=accountant_headers,
        json={
            "section_id": section_id,
            "attendance_date": "2026-10-05",
            "period_no": 0,
            "records": [{"student_id": student_id, "status": "present"}],
        },
    ).status_code == 403

    # بلا توكن
    assert client.get(
        f"/api/v1/attendance?section_id={section_id}&attendance_date=2026-10-05"
    ).status_code == 401
