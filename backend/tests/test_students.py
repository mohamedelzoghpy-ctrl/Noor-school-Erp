import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.services.setup import create_school_with_admin
from tests.helpers import bearer, create_user, login, login_activated


def create_student(client: TestClient, headers: dict, **overrides) -> dict:
    payload = {"full_name": "طالب تجريبي", **overrides}
    response = client.post("/api/v1/students", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture()
def academic_setup(admin: dict, client: TestClient) -> dict:
    headers = admin["headers"]
    year = client.post(
        "/api/v1/academic-years",
        headers=headers,
        json={
            "name": "2026-2027",
            "start_date": "2026-09-01",
            "end_date": "2027-06-30",
            "is_active": True,
        },
    ).json()
    level = client.post(
        "/api/v1/grade-levels", headers=headers, json={"name": "الصف الأول", "seq": 1}
    ).json()
    section = client.post(
        "/api/v1/sections",
        headers=headers,
        json={"academic_year_id": year["id"], "grade_level_id": level["id"], "name": "أ"},
    ).json()
    return {"year": year, "level": level, "section": section}


def test_create_students_list_search_and_pagination(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    first = create_student(client, headers, full_name="أحمد محمد")
    second = create_student(client, headers, full_name="سارة علي", gender="female")
    create_student(client, headers, full_name="محمد أحمد", student_no="CUSTOM-1")

    assert first["student_no"] == f"{first['id']:06d}"
    assert second["gender"] == "female"

    duplicate_no = client.post(
        "/api/v1/students",
        headers=headers,
        json={"full_name": "مكرر", "student_no": "CUSTOM-1"},
    )
    assert duplicate_no.status_code == 409

    page = client.get("/api/v1/students?page=1&page_size=2", headers=headers).json()
    assert page["total"] == 3
    assert len(page["items"]) == 2

    found = client.get("/api/v1/students?search=سارة", headers=headers).json()
    assert found["total"] == 1
    assert found["items"][0]["id"] == second["id"]

    by_no = client.get("/api/v1/students?search=CUSTOM-1", headers=headers).json()
    assert by_no["total"] == 1


def test_update_and_soft_delete_student(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    student = create_student(client, headers, full_name="طالب للحذف")

    patched = client.patch(
        f"/api/v1/students/{student['id']}",
        headers=headers,
        json={"full_name": "طالب معدل", "status": "transferred"},
    )
    assert patched.status_code == 200
    assert patched.json()["full_name"] == "طالب معدل"
    assert patched.json()["status"] == "transferred"

    invalid_status = client.patch(
        f"/api/v1/students/{student['id']}", headers=headers, json={"status": "unknown"}
    )
    assert invalid_status.status_code == 422

    deleted = client.delete(f"/api/v1/students/{student['id']}", headers=headers)
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/students/{student['id']}", headers=headers).status_code == 404
    assert client.get("/api/v1/students", headers=headers).json()["total"] == 0
    assert client.delete(f"/api/v1/students/{student['id']}", headers=headers).status_code == 404


def test_link_and_unlink_guardians(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    student = create_student(client, headers)

    link = client.post(
        f"/api/v1/students/{student['id']}/guardians",
        headers=headers,
        json={"full_name": "ولي الأمر الأول", "phone": "0500000001", "relation": "الأب", "is_primary": True},
    )
    assert link.status_code == 201, link.text
    first_guardian = link.json()
    assert first_guardian["is_primary"] is True

    second = client.post(
        f"/api/v1/students/{student['id']}/guardians",
        headers=headers,
        json={"full_name": "ولي الأمر الثاني", "relation": "الأم", "is_primary": True},
    )
    assert second.status_code == 201

    detail = client.get(f"/api/v1/students/{student['id']}", headers=headers).json()
    links = {item["guardian_id"]: item for item in detail["guardians"]}
    assert len(links) == 2
    assert links[first_guardian["guardian_id"]]["is_primary"] is False
    assert links[second.json()["guardian_id"]]["is_primary"] is True

    duplicate = client.post(
        f"/api/v1/students/{student['id']}/guardians",
        headers=headers,
        json={"guardian_id": first_guardian["guardian_id"], "relation": "الأب"},
    )
    assert duplicate.status_code == 409

    existing = client.get("/api/v1/guardians?search=الأول", headers=headers).json()
    assert existing["total"] == 1

    unlink = client.delete(
        f"/api/v1/students/{student['id']}/guardians/{first_guardian['guardian_id']}",
        headers=headers,
    )
    assert unlink.status_code == 200
    detail = client.get(f"/api/v1/students/{student['id']}", headers=headers).json()
    assert len(detail["guardians"]) == 1


def test_enrollment_flow(admin: dict, client: TestClient, academic_setup: dict) -> None:
    headers = admin["headers"]
    student = create_student(client, headers)
    year = academic_setup["year"]
    section = academic_setup["section"]

    enrolled = client.post(
        "/api/v1/enrollments",
        headers=headers,
        json={
            "student_id": student["id"],
            "academic_year_id": year["id"],
            "section_id": section["id"],
            "roll_no": "12",
        },
    )
    assert enrolled.status_code == 201, enrolled.text
    assert enrolled.json()["status"] == "active"

    duplicate = client.post(
        "/api/v1/enrollments",
        headers=headers,
        json={"student_id": student["id"], "academic_year_id": year["id"]},
    )
    assert duplicate.status_code == 409

    other_year = client.post(
        "/api/v1/academic-years",
        headers=headers,
        json={"name": "2027-2028", "start_date": "2027-09-01", "end_date": "2028-06-30"},
    ).json()
    wrong_year = client.post(
        "/api/v1/enrollments",
        headers=headers,
        json={
            "student_id": student["id"],
            "academic_year_id": other_year["id"],
            "section_id": section["id"],
        },
    )
    assert wrong_year.status_code == 422

    detail = client.get(f"/api/v1/students/{student['id']}", headers=headers).json()
    assert len(detail["enrollments"]) == 1
    assert detail["enrollments"][0]["section_id"] == section["id"]

    # قسم به طالب مسجل لا يُحذف
    assert client.delete(f"/api/v1/sections/{section['id']}", headers=headers).status_code == 409


def test_teacher_can_view_but_not_manage_students(admin: dict, client: TestClient) -> None:
    create_user(client, admin["headers"], "teacher", "teacher_students")
    teacher = login_activated(client, "teacher_students", "User@12345")
    teacher_headers = bearer(teacher["access_token"])

    assert client.get("/api/v1/students", headers=teacher_headers).status_code == 200

    forbidden = client.post(
        "/api/v1/students", headers=teacher_headers, json={"full_name": "طالب ممنوع"}
    )
    assert forbidden.status_code == 403

    created = create_student(client, admin["headers"])
    assert (
        client.patch(
            f"/api/v1/students/{created['id']}", headers=teacher_headers, json={"full_name": "تعديل"}
        ).status_code
        == 403
    )


def test_school_isolation(
    admin: dict, client: TestClient, db_factory: sessionmaker
) -> None:
    student = create_student(client, admin["headers"], full_name="طالب المدرسة الأولى")

    session = db_factory()
    try:
        create_school_with_admin(
            session,
            school_name="مدرسة ثانية",
            school_code="SECOND",
            admin_username="admin2",
            admin_password="Admin@12345",
            admin_full_name="مدير الثانية",
        )
        session.commit()
    finally:
        session.close()

    second_login = login(client, "admin2", "Admin@12345", "SECOND")
    second_headers = bearer(second_login["access_token"])

    listing = client.get("/api/v1/students", headers=second_headers).json()
    assert listing["total"] == 0

    assert client.get(f"/api/v1/students/{student['id']}", headers=second_headers).status_code == 404
    assert (
        client.patch(
            f"/api/v1/students/{student['id']}",
            headers=second_headers,
            json={"full_name": "تعديل ممنوع"},
        ).status_code
        == 404
    )

    # سنة المدرسة الأولى غير مرئية للثانية
    year = client.post(
        "/api/v1/academic-years",
        headers=admin["headers"],
        json={"name": "2026-2027", "start_date": "2026-09-01", "end_date": "2027-06-30"},
    ).json()
    assert (
        client.post(
            "/api/v1/enrollments",
            headers=second_headers,
            json={"student_id": student["id"], "academic_year_id": year["id"]},
        ).status_code
        == 404
    )
