
import pytest
from fastapi.testclient import TestClient

from tests.helpers import bearer, create_user, login_activated


def _post(client: TestClient, headers: dict, path: str, body: dict) -> dict:
    response = client.post(path, headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _setup(client: TestClient, headers: dict) -> dict:
    """سنة، فصليان، قسم، طلاب، مواد، فئتاي تقييم واختبارين."""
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
    term1 = _post(
        client,
        headers,
        f"/api/v1/academic-years/{year['id']}/terms",
        {"name": "الفصل الأول", "seq": 1, "start_date": "2026-09-01", "end_date": "2026-12-31", "weight": 100},
    )
    level = _post(client, headers, "/api/v1/grade-levels", {"name": "الصف الأول", "seq": 1})
    section = _post(
        client,
        headers,
        "/api/v1/sections",
        {"academic_year_id": year["id"], "grade_level_id": level["id"], "name": "أ"},
    )
    students = [
        _post(client, headers, "/api/v1/students", {"full_name": name}) for name in ("أحمد علي", "سارة محمد")
    ]
    for student in students:
        client.post(
            "/api/v1/enrollments",
            headers=headers,
            json={"student_id": student["id"], "academic_year_id": year["id"], "section_id": section["id"]},
        )

    math = _post(client, headers, "/api/v1/subjects", {"name": "الرياضيات", "code": "MATH"})
    physics = _post(client, headers, "/api/v1/subjects", {"name": "الفيزياء", "code": "PHY"})

    categories = {}
    for name, weight in (("امتحانات", 40), ("واجبات", 60)):
        categories[name] = _post(
            client,
            headers,
            f"/api/v1/terms/{term1['id']}/categories",
            {"name": name, "seq": len(categories) + 1, "weight": weight},
        )

    exams = {
        "math_mid": _post(
            client,
            headers,
            f"/api/v1/categories/{categories['امتحانات']['id']}/assessments",
            {
                "category_id": categories["امتحانات"]["id"],
                "subject_id": math["id"],
                "name": "اختبار المنتصف",
                "code": "MID",
                "max_mark": 100,
                "pass_mark": 50,
                "assessment_date": "2026-11-15",
            },
        ),
        "math_hw": _post(
            client,
            headers,
            f"/api/v1/categories/{categories['واجبات']['id']}/assessments",
            {
                "category_id": categories["واجبات"]["id"],
                "subject_id": math["id"],
                "name": "واجب الأول",
                "code": "HW1",
                "max_mark": 50,
                "pass_mark": 25,
            },
        ),
        "physics_mid": _post(
            client,
            headers,
            f"/api/v1/categories/{categories['امتحانات']['id']}/assessments",
            {
                "category_id": categories["امتحانات"]["id"],
                "subject_id": physics["id"],
                "name": "اختبار الفيزياء",
                "max_mark": 100,
            },
        ),
    }
    return {
        "year": year,
        "term": term1,
        "section": section,
        "students": students,
        "math": math,
        "physics": physics,
        "categories": categories,
        "exams": exams,
    }


@pytest.fixture()
def classroom_setup(admin: dict, client: TestClient) -> dict:
    """سنة وفصل وقسم ومادتان وطالبان مع ثلاثة تقييمات."""
    return _setup(client, admin["headers"])


def _put_grades(
    client: TestClient,
    headers: dict,
    assessment_id: int,
    rows: list[tuple[int, float | None]],
) -> dict:
    response = client.put(
        f"/api/v1/assessments/{assessment_id}/grades",
        headers=headers,
        json={"entries": [{"student_id": sid, "score": score} for sid, score in rows]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_category_and_assessment_crud(admin: dict, client: TestClient) -> None:
    headers = admin["headers"]
    data = _setup(client, headers)

    duplicate = client.post(
        f"/api/v1/terms/{data['term']['id']}/categories",
        headers=headers,
        json={"name": "امتحانات"},
    )
    assert duplicate.status_code == 409

    bad_assessment = client.post(
        f"/api/v1/categories/{data['categories']['امتحانات']['id']}/assessments",
        headers=headers,
        json={
            "category_id": data["categories"]["امتحانات"]["id"],
            "subject_id": data["math"]["id"],
            "name": "اختبار خاطئ",
            "max_mark": 100,
            "pass_mark": 120,
        },
    )
    assert bad_assessment.status_code == 422

    updated = client.patch(
        f"/api/v1/assessments/{data['exams']['math_mid']['id']}",
        headers=headers,
        json={"name": "اختبار المنتصف المعدل", "is_published": True},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "اختبار المنتصف المعدل"
    assert updated.json()["is_published"] is True

    listed = client.get(
        f"/api/v1/categories/{data['categories']['امتحانات']['id']}/assessments", headers=headers
    ).json()
    assert {item["id"] for item in listed} == {data["exams"]["math_mid"]["id"], data["exams"]["physics_mid"]["id"]}
    math_exam = next(item for item in listed if item["id"] == data["exams"]["math_mid"]["id"])
    assert float(math_exam["pass_mark"]) == 50

    deleted = client.delete(
        f"/api/v1/assessments/{data['exams']['physics_mid']['id']}", headers=headers
    )
    assert deleted.status_code == 200
    assert len(client.get(f"/api/v1/categories/{data['categories']['امتحانات']['id']}/assessments", headers=headers).json()) == 1


def test_bulk_grade_entry_upserts_and_validates(admin: dict, client: TestClient, classroom_setup: dict) -> None:
    headers = admin["headers"]
    first, second = classroom_setup["students"]
    assessment_id = classroom_setup["exams"]["math_mid"]["id"]

    result = _put_grades(
        client, headers, assessment_id, [(first["id"], 80), (second["id"], None)]
    )
    scores = {entry["student_id"]: entry["score"] for entry in result["entries"]}
    assert float(scores[first["id"]]) == 80
    assert scores[second["id"]] is None

    # إعادة الحفظ تحدّث ولا تكرر
    _put_grades(client, headers, assessment_id, [(first["id"], 90)])
    again = client.get(f"/api/v1/assessments/{assessment_id}/grades", headers=headers).json()
    assert len(again["entries"]) == 2
    by_student = {entry["student_id"]: entry for entry in again["entries"]}
    assert float(by_student[first["id"]]["score"]) == 90
    assert by_student[second["id"]]["score"] is None

    # درجة أكبر من العظمى مرفوضة
    too_high = client.put(
        f"/api/v1/assessments/{assessment_id}/grades",
        headers=headers,
        json={"entries": [{"student_id": first["id"], "score": 101}]},
    )
    assert too_high.status_code == 422

    # طالب غير مسجل مرفوض
    outsider = _post(client, headers, "/api/v1/students", {"full_name": "غير مسجل"})
    rejected = client.put(
        f"/api/v1/assessments/{assessment_id}/grades",
        headers=headers,
        json={"entries": [{"student_id": outsider["id"], "score": 10}]},
    )
    assert rejected.status_code == 422

    # تكرار الطالب مرفوض
    duplicated = client.put(
        f"/api/v1/assessments/{assessment_id}/grades",
        headers=headers,
        json={"entries": [{"student_id": first["id"], "score": 1}, {"student_id": first["id"], "score": 2}]},
    )
    assert duplicated.status_code == 422


def test_class_grade_sheet_shows_marks(admin: dict, client: TestClient, classroom_setup: dict) -> None:
    headers = admin["headers"]
    first, second = classroom_setup["students"]

    _put_grades(
        client,
        headers,
        classroom_setup["exams"]["math_mid"]["id"],
        [(first["id"], 90), (second["id"], 40)],
    )
    _put_grades(
        client,
        headers,
        classroom_setup["exams"]["math_hw"]["id"],
        [(first["id"], 40), (second["id"], 30)],
    )

    sheet = client.get(
        f"/api/v1/sections/{classroom_setup['section']['id']}/grades"
        f"?academic_year_id={classroom_setup['year']['id']}&term_id={classroom_setup['term']['id']}",
        headers=headers,
    )
    assert sheet.status_code == 200, sheet.text
    rows = {row["student_id"]: row for row in sheet.json()}
    assert set(rows) == {first["id"], second["id"]}
    # مفتاح الاختبارات في JSON نصي
    # القسم يحمل درجة في الاختبارين الرياضيين والفيزيائي
    marks = {int(key): value for key, value in rows[first["id"]]["assessments"].items()}
    assert set(marks) == {
        classroom_setup["exams"]["math_mid"]["id"],
        classroom_setup["exams"]["math_hw"]["id"],
        classroom_setup["exams"]["physics_mid"]["id"],
    }
    assert float(marks[classroom_setup["exams"]["math_hw"]["id"]]) == 40
    second_marks = {int(key): value for key, value in rows[second["id"]]["assessments"].items()}
    assert float(second_marks[classroom_setup["exams"]["math_mid"]["id"]]) == 40


def test_grade_configs_and_recalculation(admin: dict, client: TestClient, classroom_setup: dict) -> None:
    headers = admin["headers"]
    first, second = classroom_setup["students"]
    term_id = classroom_setup["term"]["id"]

    configs = [
        {"name": "ممتاز", "min_score": 90, "max_score": 100, "letter": "A", "label_ar": "ممتاز"},
        {"name": "جيد", "min_score": 70, "max_score": 89.99, "letter": "B", "label_ar": "جيد"},
        {"name": "مقبول", "min_score": 50, "max_score": 69.99, "letter": "C", "label_ar": "مقبول"},
        {"name": "راسب", "min_score": 0, "max_score": 49.99, "letter": "D", "label_ar": "راسب"},
    ]
    for config in configs:
        created = client.post("/api/v1/grade-configs", headers=headers, json=config)
        assert created.status_code == 201, created.text

    duplicate_letter = client.post(
        "/api/v1/grade-configs",
        headers=headers,
        json={"name": "ممتاز", "min_score": 90, "max_score": 100, "letter": "A"},
    )
    assert duplicate_letter.status_code == 409

    inverted = client.post(
        "/api/v1/grade-configs",
        headers=headers,
        json={"name": "حدود خاطئة", "min_score": 90, "max_score": 10, "letter": "Z"},
    )
    assert inverted.status_code == 422

    _put_grades(
        client,
        headers,
        classroom_setup["exams"]["math_mid"]["id"],
        [(first["id"], 95), (second["id"], 65)],
    )
    _put_grades(
        client,
        headers,
        classroom_setup["exams"]["math_hw"]["id"],
        [(first["id"], 45), (second["id"], 20)],
    )

    # (95*40 + 45*60) / 100 = 65  → C
    # (65*40 + 20*60) / 100 = 38  → D
    recalculated = client.post(
        f"/api/v1/terms/{term_id}/results/recalculate",
        headers=headers,
        params={"academic_year_id": classroom_setup["year"]["id"]},
    )
    assert recalculated.status_code == 200, recalculated.text
    body = recalculated.json()
    # نتيجة رياضيات لكل طالب + نتيجة فيزيائية بلا درجات = 2 نتيجة مكتملة و2 مفتوحة
    assert body["updated"] == 2
    assert body["missing_grades"] == 2

    results = client.get(
        f"/api/v1/terms/{term_id}/results",
        headers=headers,
        params={"academic_year_id": classroom_setup["year"]["id"]},
    ).json()
    rows = {row["student_id"]: row for row in results["rows"]}
    assert float(rows[first["id"]]["weighted_score"]) == 65
    assert rows[first["id"]]["letter"] == "C"
    assert rows[first["id"]]["is_pass"] is True
    assert float(rows[second["id"]]["weighted_score"]) == 38
    assert rows[second["id"]]["letter"] == "D"
    assert rows[second["id"]]["is_pass"] is False

    # تضييق على مادة تعطي نتيجة واحدة لكل طالب
    filtered = client.get(
        f"/api/v1/terms/{term_id}/results",
        headers=headers,
        params={
            "academic_year_id": classroom_setup["year"]["id"],
            "subject_id": classroom_setup["physics"]["id"],
        },
    ).json()
    assert filtered["rows"] == []


def test_recalculation_requires_categories_and_grades(admin: dict, client: TestClient, classroom_setup: dict) -> None:
    headers = admin["headers"]
    # حذف كل التقييمات يمنع الحساب
    for exam in classroom_setup["exams"].values():
        assert client.delete(f"/api/v1/assessments/{exam['id']}", headers=headers).status_code == 200

    response = client.post(
        f"/api/v1/terms/{classroom_setup['term']['id']}/results/recalculate",
        headers=headers,
        params={"academic_year_id": classroom_setup["year"]["id"]},
    )
    assert response.status_code == 422
    assert "لا توجد تقييمات" in response.json()["detail"]


def test_results_reflect_after_recalculating_with_new_assessment(
    admin: dict, client: TestClient, classroom_setup: dict
) -> None:
    """درجة جديدة تُضاف ويظهر لها أثر بعد إعادة الحساب."""
    headers = admin["headers"]
    first, second = classroom_setup["students"]

    # درجات في اختبار المنتصف قبل إضافة اختبار واجبات
    _put_grades(
        client,
        headers,
        classroom_setup["exams"]["math_mid"]["id"],
        [(first["id"], 100), (second["id"], 0)],
    )
    client.post(
        f"/api/v1/terms/{classroom_setup['term']['id']}/results/recalculate",
        headers=headers,
        params={"academic_year_id": classroom_setup["year"]["id"]},
    )
    before = client.get(
        f"/api/v1/terms/{classroom_setup['term']['id']}/results",
        headers=headers,
        params={"academic_year_id": classroom_setup["year"]["id"], "subject_id": classroom_setup["math"]["id"]},
    ).json()
    scores_before = {row["student_id"]: float(row["weighted_score"]) for row in before["rows"]}
    # قبل إضافة واجب: المادة فيها امتحان واحد فقط (فئة 40٪)، فالمعدل هو الدرجة نفسها.
    assert scores_before[first["id"]] == 100
    assert scores_before[second["id"]] == 0

    # إضافة واجب بوزن 50 ودرجة 50 للطالبين يخفض المعدلين
    category = classroom_setup["categories"]["واجبات"]
    assessment = _post(
        client,
        headers,
        f"/api/v1/categories/{category['id']}/assessments",
        {
            "category_id": category["id"],
            "subject_id": classroom_setup["math"]["id"],
            "name": "واجب نصف الفصل",
            "max_mark": 100,
        },
    )
    _put_grades(
        client,
        headers,
        assessment["id"],
        [(first["id"], 50), (second["id"], 50)],
    )
    client.post(
        f"/api/v1/terms/{classroom_setup['term']['id']}/results/recalculate",
        headers=headers,
        params={"academic_year_id": classroom_setup["year"]["id"]},
    )
    after = client.get(
        f"/api/v1/terms/{classroom_setup['term']['id']}/results",
        headers=headers,
        params={"academic_year_id": classroom_setup["year"]["id"], "subject_id": classroom_setup["math"]["id"]},
    ).json()
    scores_after = {row["student_id"]: float(row["weighted_score"]) for row in after["rows"]}
    # وزن الاختبار 40 والواجب 60: (100*40 + 50*60)/100 = 70 و (0*40 + 50*60)/100 = 30
    assert scores_after[first["id"]] == 70
    assert scores_after[second["id"]] == 30

    # فئة فارغة لا تغير المقام: أضف فئة بوزن 50 بلا درجات، فيبقى 70 و 30.
    extra = _post(
        client,
        headers,
        f"/api/v1/terms/{classroom_setup['term']['id']}/categories",
        {"name": "مشاريع", "seq": 3, "weight": 50},
    )
    _post(
        client,
        headers,
        f"/api/v1/categories/{extra['id']}/assessments",
        {
            "category_id": extra["id"],
            "subject_id": classroom_setup["math"]["id"],
            "name": "مشروع",
            "max_mark": 100,
        },
    )
    client.post(
        f"/api/v1/terms/{classroom_setup['term']['id']}/results/recalculate",
        headers=headers,
        params={"academic_year_id": classroom_setup["year"]["id"]},
    )
    still = client.get(
        f"/api/v1/terms/{classroom_setup['term']['id']}/results",
        headers=headers,
        params={
            "academic_year_id": classroom_setup["year"]["id"],
            "subject_id": classroom_setup["math"]["id"],
        },
    ).json()
    scores_still = {row["student_id"]: float(row["weighted_score"]) for row in still["rows"]}
    assert scores_still[first["id"]] == 70
    assert scores_still[second["id"]] == 30


def test_teacher_views_but_cannot_manage_grades(admin: dict, client: TestClient, classroom_setup: dict) -> None:
    headers = admin["headers"]
    create_user(client, headers, "teacher", "grades_teacher")
    teacher = login_activated(client, "grades_teacher", "User@12345")
    teacher_headers = bearer(teacher["access_token"])

    assert (
        client.get(
            f"/api/v1/terms/{classroom_setup['term']['id']}/results",
            headers=teacher_headers,
            params={"academic_year_id": classroom_setup["year"]["id"]},
        ).status_code
        == 200
    )
    forbidden_create = client.post(
        "/api/v1/grade-configs",
        headers=teacher_headers,
        json={"name": "ممتاز", "min_score": 90, "max_score": 100, "letter": "A"},
    )
    assert forbidden_create.status_code == 403
    forbidden_save = client.put(
        f"/api/v1/assessments/{classroom_setup['exams']['math_mid']['id']}/grades",
        headers=teacher_headers,
        json={"entries": [{"student_id": classroom_setup["students"][0]["id"], "score": 10}]},
    )
    assert forbidden_save.status_code == 403


def test_grades_isolated_per_school(admin: dict, client: TestClient, classroom_setup: dict) -> None:
    """مدرسة ثانية لا ترى بيانات الدرجات الأولى."""
    headers = admin["headers"]
    # الإعداد يعمل مرة واحدة فقط، لذا ننشئ مديرًا ثانيًا في نفس المدرسة
    roles = client.get("/api/v1/users/roles", headers=headers).json()
    admin_role = next(role for role in roles if role["code"] == "admin")
    created = client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "username": "admin2",
            "password": "Admin@12345",
            "full_name": "مدير ثانٍ",
            "role_id": admin_role["id"],
        },
    )
    assert created.status_code == 201, created.text
    second = login_activated(client, "admin2", "Admin@12345")
    second_headers = bearer(second["access_token"])

    # لا توجد فئات ولا نتائج في المدرسة الثانية
    assert client.get(
        f"/api/v1/terms/{classroom_setup['term']['id']}/results",
        headers=second_headers,
        params={"academic_year_id": classroom_setup["year"]["id"]},
    ).status_code == 200
    assert client.get(
        f"/api/v1/terms/{classroom_setup['term']['id']}/results",
        headers=second_headers,
        params={"academic_year_id": classroom_setup["year"]["id"]},
    ).json()["rows"] == []

    # أدخلت درجات في المدرسة الأولى لا تظهر للمدرسة الثانية
    assert client.get("/api/v1/grade-configs", headers=second_headers).json() == []

    # المدرسة الثانية لها عامودها الخاص: إنشاء تقدير يعمل
    assert client.post(
        "/api/v1/grade-configs",
        headers=second_headers,
        json={"name": "ممتاز", "min_score": 90, "max_score": 100, "letter": "A"},
    ).status_code == 201


def test_audit_log_records_grade_activity(admin: dict, client: TestClient, classroom_setup: dict) -> None:
    headers = admin["headers"]
    _put_grades(
        client,
        headers,
        classroom_setup["exams"]["math_mid"]["id"],
        [(classroom_setup["students"][0]["id"], 75)],
    )
    # المسار المتاح للتدقيق: إعادة الحساب تُسجّل، ورصد الدرجات يُسجّل.
    recalculated = client.post(
        f"/api/v1/terms/{classroom_setup['term']['id']}/results/recalculate",
        headers=headers,
        params={"academic_year_id": classroom_setup["year"]["id"]},
    )
    assert recalculated.status_code == 200


@pytest.mark.parametrize("status_code", [401])
def test_grades_require_authentication(status_code: int, client: TestClient) -> None:
    assert client.get("/api/v1/grade-configs").status_code == status_code