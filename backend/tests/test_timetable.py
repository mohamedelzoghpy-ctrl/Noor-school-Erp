from fastapi.testclient import TestClient

from tests.helpers import bearer, create_user, login_activated


def _post(client: TestClient, headers: dict, path: str, body: dict) -> dict:
    response = client.post(path, headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _setup_dataset(client: TestClient, headers: dict) -> dict:
    """سنة وصف وقسمان ومادتان ومعلمان وأربع حصص دراسية."""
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
    section_a = _post(
        client,
        headers,
        "/api/v1/sections",
        {"academic_year_id": year["id"], "grade_level_id": level["id"], "name": "أ"},
    )
    section_b = _post(
        client,
        headers,
        "/api/v1/sections",
        {"academic_year_id": year["id"], "grade_level_id": level["id"], "name": "ب"},
    )
    math = _post(client, headers, "/api/v1/subjects", {"name": "الرياضيات", "code": "MATH"})
    arabic = _post(client, headers, "/api/v1/subjects", {"name": "العربية", "code": "AR"})
    teacher = _post(client, headers, "/api/v1/staff", {"full_name": "معلم الرياضيات"})
    return {
        "year": year,
        "section_a": section_a,
        "section_b": section_b,
        "math": math,
        "arabic": arabic,
        "teacher": teacher,
    }


def test_save_and_replace_timetable(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    data = _setup_dataset(client, headers)
    section_id = data["section_a"]["id"]

    saved = client.put(
        f"/api/v1/timetable?section_id={section_id}",
        headers=headers,
        json={
            "slots": [
                {"day_of_week": 0, "period_no": 1, "subject_id": data["math"]["id"], "staff_id": data["teacher"]["id"]},
                {"day_of_week": 0, "period_no": 2, "subject_id": data["arabic"]["id"]},
            ]
        },
    )
    assert saved.status_code == 200, saved.text
    assert len(saved.json()) == 2

    listed = client.get(f"/api/v1/timetable?section_id={section_id}", headers=headers).json()
    assert [(slot["day_of_week"], slot["period_no"]) for slot in listed] == [(0, 1), (0, 2)]
    assert listed[0]["staff_id"] == data["teacher"]["id"]

    # الاستبدال الكامل يحذف الحصص القديمة
    replaced = client.put(
        f"/api/v1/timetable?section_id={section_id}",
        headers=headers,
        json={"slots": [{"day_of_week": 1, "period_no": 3, "subject_id": data["math"]["id"]}]},
    )
    assert replaced.status_code == 200
    listed = client.get(f"/api/v1/timetable?section_id={section_id}", headers=headers).json()
    assert len(listed) == 1
    assert listed[0]["day_of_week"] == 1
    assert listed[0]["period_no"] == 3


def test_teacher_conflict_across_sections(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    data = _setup_dataset(client, headers)

    first = client.put(
        f"/api/v1/timetable?section_id={data['section_a']['id']}",
        headers=headers,
        json={
            "slots": [
                {"day_of_week": 0, "period_no": 1, "subject_id": data["math"]["id"], "staff_id": data["teacher"]["id"]}
            ]
        },
    )
    assert first.status_code == 200, first.text

    conflict = client.put(
        f"/api/v1/timetable?section_id={data['section_b']['id']}",
        headers=headers,
        json={
            "slots": [
                {"day_of_week": 0, "period_no": 1, "subject_id": data["arabic"]["id"], "staff_id": data["teacher"]["id"]}
            ]
        },
    )
    assert conflict.status_code == 409
    assert "المعلم مشغول" in conflict.json()["detail"]

    # بلا معلم أو في وقت مختلف يمر
    ok = client.put(
        f"/api/v1/timetable?section_id={data['section_b']['id']}",
        headers=headers,
        json={
            "slots": [
                {"day_of_week": 0, "period_no": 2, "subject_id": data["arabic"]["id"], "staff_id": data["teacher"]["id"]}
            ]
        },
    )
    assert ok.status_code == 200


def test_timetable_validation_errors(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    data = _setup_dataset(client, headers)
    section_id = data["section_a"]["id"]

    duplicate_slot = client.put(
        f"/api/v1/timetable?section_id={section_id}",
        headers=headers,
        json={
            "slots": [
                {"day_of_week": 0, "period_no": 1, "subject_id": data["math"]["id"]},
                {"day_of_week": 0, "period_no": 1, "subject_id": data["arabic"]["id"]},
            ]
        },
    )
    assert duplicate_slot.status_code == 422

    bad_day = client.put(
        f"/api/v1/timetable?section_id={section_id}",
        headers=headers,
        json={"slots": [{"day_of_week": 9, "period_no": 1, "subject_id": data["math"]["id"]}]},
    )
    assert bad_day.status_code == 422

    unknown_subject = client.put(
        f"/api/v1/timetable?section_id={section_id}",
        headers=headers,
        json={"slots": [{"day_of_week": 0, "period_no": 1, "subject_id": 999999}]},
    )
    assert unknown_subject.status_code == 404

    unknown_section = client.put(
        "/api/v1/timetable?section_id=999999", headers=headers, json={"slots": []}
    )
    assert unknown_section.status_code == 404


def test_staff_delete_guard_and_periods(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    data = _setup_dataset(client, headers)

    client.put(
        f"/api/v1/timetable?section_id={data['section_a']['id']}",
        headers=headers,
        json={
            "slots": [
                {"day_of_week": 0, "period_no": 1, "subject_id": data["math"]["id"], "staff_id": data["teacher"]["id"]}
            ]
        },
    )
    blocked = client.delete(f"/api/v1/staff/{data['teacher']['id']}", headers=headers)
    assert blocked.status_code == 409

    period = _post(client, headers, "/api/v1/periods", {"seq": 1, "name": "الحصة الأولى"})
    duplicate = client.post("/api/v1/periods", headers=headers, json={"seq": 1})
    assert duplicate.status_code == 409
    periods = client.get("/api/v1/periods", headers=headers).json()
    assert [item["seq"] for item in periods] == [1]
    assert client.delete(f"/api/v1/periods/{period['id']}", headers=headers).status_code == 200


def test_teacher_views_but_cannot_manage_timetable(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    data = _setup_dataset(client, headers)
    create_user(client, headers, "teacher", "timetable_teacher")
    teacher = login_activated(client, "timetable_teacher", "User@12345")
    teacher_headers = bearer(teacher["access_token"])

    section_id = data["section_a"]["id"]
    assert client.get(f"/api/v1/timetable?section_id={section_id}", headers=teacher_headers).status_code == 200

    forbidden = client.put(
        f"/api/v1/timetable?section_id={section_id}",
        headers=teacher_headers,
        json={"slots": []},
    )
    assert forbidden.status_code == 403

    forbidden_staff = client.post(
        "/api/v1/staff", headers=teacher_headers, json={"full_name": "معلم جديد"}
    )
    assert forbidden_staff.status_code == 403
