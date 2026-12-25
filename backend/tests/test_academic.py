from fastapi.testclient import TestClient

from tests.helpers import bearer, create_user, login_activated


def create_year(client: TestClient, headers: dict, **overrides) -> dict:
    payload = {
        "name": "2026-2027",
        "start_date": "2026-09-01",
        "end_date": "2027-06-30",
        "is_active": True,
        **overrides,
    }
    response = client.post("/api/v1/academic-years", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def create_level(client: TestClient, headers: dict, name: str = "الصف الأول", seq: int = 1) -> dict:
    response = client.post(
        "/api/v1/grade-levels", headers=headers, json={"name": name, "seq": seq}
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_section(client: TestClient, headers: dict, year_id: int, level_id: int, name: str = "أ") -> dict:
    response = client.post(
        "/api/v1/sections",
        headers=headers,
        json={
            "academic_year_id": year_id,
            "grade_level_id": level_id,
            "name": name,
            "capacity": 30,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_year_lifecycle_and_single_active(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    year1 = create_year(client, headers, name="2025-2026", start_date="2025-09-01", end_date="2026-06-30")
    year2 = create_year(client, headers, name="2026-2027", start_date="2026-09-01", end_date="2027-06-30")

    years = {item["id"]: item for item in client.get("/api/v1/academic-years", headers=headers).json()}
    assert years[year1["id"]]["is_active"] is False
    assert years[year2["id"]]["is_active"] is True

    duplicate = client.post(
        "/api/v1/academic-years",
        headers=headers,
        json={"name": "2026-2027", "start_date": "2026-09-01", "end_date": "2027-06-30"},
    )
    assert duplicate.status_code == 409

    bad_dates = client.post(
        "/api/v1/academic-years",
        headers=headers,
        json={"name": "سيئة", "start_date": "2026-09-01", "end_date": "2026-01-01"},
    )
    assert bad_dates.status_code == 422

    patched = client.patch(
        f"/api/v1/academic-years/{year1['id']}",
        headers=headers,
        json={"name": "2025-2026 معدلة", "is_active": True},
    )
    assert patched.status_code == 200
    updated = patched.json()
    assert updated["name"] == "2025-2026 معدلة"
    years = {item["id"]: item for item in client.get("/api/v1/academic-years", headers=headers).json()}
    assert years[year1["id"]]["is_active"] is True
    assert years[year2["id"]]["is_active"] is False


def test_terms_crud_and_unique_seq(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    year = create_year(client, headers)

    for seq, name in ((1, "الفصل الأول"), (2, "الفصل الثاني")):
        response = client.post(
            f"/api/v1/academic-years/{year['id']}/terms",
            headers=headers,
            json={
                "name": name,
                "seq": seq,
                "start_date": f"2026-0{seq}-01",
                "end_date": f"2026-0{seq + 3}-30",
                "weight": 50,
            },
        )
        assert response.status_code == 201, response.text

    duplicate = client.post(
        f"/api/v1/academic-years/{year['id']}/terms",
        headers=headers,
        json={"name": "مكرر", "seq": 1, "start_date": "2026-09-01", "end_date": "2026-12-31"},
    )
    assert duplicate.status_code == 409

    terms = client.get(f"/api/v1/academic-years/{year['id']}/terms", headers=headers).json()
    assert [term["seq"] for term in terms] == [1, 2]

    rename = client.patch(
        f"/api/v1/terms/{terms[0]['id']}", headers=headers, json={"name": "الفصل الأول المعدل"}
    )
    assert rename.status_code == 200
    assert rename.json()["name"] == "الفصل الأول المعدل"

    deleted = client.delete(f"/api/v1/terms/{terms[1]['id']}", headers=headers)
    assert deleted.status_code == 200
    assert len(client.get(f"/api/v1/academic-years/{year['id']}/terms", headers=headers).json()) == 1


def test_levels_sections_subjects_and_delete_guards(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    year = create_year(client, headers)
    level = create_level(client, headers)
    section = create_section(client, headers, year["id"], level["id"])

    duplicate_level = client.post(
        "/api/v1/grade-levels", headers=headers, json={"name": level["name"]}
    )
    assert duplicate_level.status_code == 409

    duplicate_section = client.post(
        "/api/v1/sections",
        headers=headers,
        json={"academic_year_id": year["id"], "grade_level_id": level["id"], "name": section["name"]},
    )
    assert duplicate_section.status_code == 409

    subject_response = client.post(
        "/api/v1/subjects",
        headers=headers,
        json={
            "name": "الرياضيات",
            "code": "MATH",
            "grade_level_id": level["id"],
            "weekly_periods": 5,
            "max_mark": 100,
            "pass_mark": 50,
        },
    )
    assert subject_response.status_code == 201, subject_response.text
    subject = subject_response.json()
    assert subject["max_mark"] == 100

    bad_subject = client.post(
        "/api/v1/subjects",
        headers=headers,
        json={"name": "علوم", "max_mark": 50, "pass_mark": 60},
    )
    assert bad_subject.status_code == 422

    filtered = client.get(f"/api/v1/sections?academic_year_id={year['id']}", headers=headers).json()
    assert [item["id"] for item in filtered] == [section["id"]]
    assert len(client.get(f"/api/v1/subjects?grade_level_id={level['id']}", headers=headers).json()) == 1

    assert client.delete(f"/api/v1/academic-years/{year['id']}", headers=headers).status_code == 409
    assert client.delete(f"/api/v1/grade-levels/{level['id']}", headers=headers).status_code == 409

    assert client.delete(f"/api/v1/subjects/{subject['id']}", headers=headers).status_code == 200
    assert client.delete(f"/api/v1/sections/{section['id']}", headers=headers).status_code == 200
    assert client.delete(f"/api/v1/grade-levels/{level['id']}", headers=headers).status_code == 200
    assert client.delete(f"/api/v1/academic-years/{year['id']}", headers=headers).status_code == 200


def test_teacher_reads_but_cannot_manage_academic(admin: dict, client: TestClient) -> None:
    create_user(client, admin["headers"], "teacher", "teacher_academic")
    teacher = login_activated(client, "teacher_academic", "User@12345")
    teacher_headers = bearer(teacher["access_token"])

    assert client.get("/api/v1/academic-years", headers=teacher_headers).status_code == 200
    forbidden = client.post(
        "/api/v1/academic-years",
        headers=teacher_headers,
        json={"name": "ممنوعة", "start_date": "2026-09-01", "end_date": "2027-06-30"},
    )
    assert forbidden.status_code == 403
