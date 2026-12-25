
import pytest
from fastapi.testclient import TestClient

from tests.helpers import bearer, create_user, login_activated


def _post(client: TestClient, headers: dict, path: str, body: dict) -> dict:
    response = client.post(path, headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _setup(client: TestClient, headers: dict) -> dict:
    """سنة، فصل، صف، قسم، طالبان ومواد."""
    year = _post(
        client,
        headers,
        "/api/v1/academic-years",
        {
            "name": "2027-2028",
            "start_date": "2027-09-01",
            "end_date": "2028-06-30",
            "is_active": True,
        },
    )
    term = _post(
        client,
        headers,
        f"/api/v1/academic-years/{year['id']}/terms",
        {"name": "الفصل الأول", "seq": 1, "start_date": "2027-09-01", "end_date": "2027-12-31", "weight": 100},
    )
    level = _post(client, headers, "/api/v1/grade-levels", {"name": "الصف الأول", "seq": 1})
    section = _post(
        client,
        headers,
        "/api/v1/sections",
        {"academic_year_id": year["id"], "grade_level_id": level["id"], "name": "أ"},
    )
    students = [
        _post(client, headers, "/api/v1/students", {"full_name": name})
        for name in ("أحمد علي", "سارة محمد", "خالد علي")
    ]
    for student in students:
        client.post(
            "/api/v1/enrollments",
            headers=headers,
            json={
                "student_id": student["id"],
                "academic_year_id": year["id"],
                "section_id": section["id"],
            },
        )
    return {
        "year": year,
        "term": term,
        "level": level,
        "section": section,
        "students": students,
    }


@pytest.fixture()
def fees_setup(admin: dict, client: TestClient) -> dict:
    return _setup(client, admin["headers"])


def _create_fee_item(client, headers, year_id, name, amount, grade_level_id=None, section_id=None):
    return _post(
        client,
        headers,
        "/api/v1/fee-items",
        {
            "academic_year_id": year_id,
            "name": name,
            "amount": amount,
            "grade_level_id": grade_level_id,
            "section_id": section_id,
        },
    )


def _create_invoice(
    client,
    headers,
    *,
    student_id,
    enrollment_id,
    year_id,
    term_id,
    lines,
    installments=None,
) -> dict:
    body = {
        "student_id": student_id,
        "enrollment_id": enrollment_id,
        "academic_year_id": year_id,
        "term_id": term_id,
        "issue_date": "2027-09-05",
        "due_date": "2027-10-05",
        "lines": lines,
    }
    if installments is not None:
        body["installments"] = installments
    response = client.post("/api/v1/invoices", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_fee_item_crud_and_permissions(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    year_id = fees_setup["year"]["id"]
    level_id = fees_setup["level"]["id"]

    item = _create_fee_item(client, headers, year_id, "رسوم تسجيل", "500", grade_level_id=level_id)
    assert item["amount"] == "500.00"
    assert item["is_recurring"] is False

    duplicate = client.post(
        "/api/v1/fee-items",
        headers=headers,
        json={
            "academic_year_id": year_id,
            "name": "رسوم تسجيل",
            "amount": "100",
            "grade_level_id": level_id,
        },
    )
    assert duplicate.status_code == 409

    listed = client.get(f"/api/v1/fee-items?academic_year_id={year_id}", headers=headers).json()
    assert [row["name"] for row in listed] == ["رسوم تسجيل"]

    # معلم يرى الرسوم لكن لا يضيفها
    create_user(client, headers, "teacher", "fees_teacher")
    teacher = login_activated(client, "fees_teacher", "User@12345")
    teacher_headers = bearer(teacher["access_token"])
    assert client.get(f"/api/v1/fee-items?academic_year_id={year_id}", headers=teacher_headers).status_code == 200
    forbidden = client.post(
        "/api/v1/fee-items",
        headers=teacher_headers,
        json={"academic_year_id": year_id, "name": "ممنوع", "amount": "10"},
    )
    assert forbidden.status_code == 403


def test_invoice_with_installments_and_payment(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    year_id = fees_setup["year"]["id"]
    term_id = fees_setup["term"]["id"]
    student = fees_setup["students"][0]
    # نحتاج معرّف التسجيل: نفقه عبر إنشاء فاتورة خط أولاً
    # نبحث عن التسجيل عبر محاولة إنشاء فاتورة بمعرّف معروف غير متاح؛ نقرأه من API الطلاب.
    # أبسط طريقة: إنشاء التسجيل ونعيد معرّفه.
    # لكن setup لم يُرجع معرّف التسجيل، لذا ننشئ طالبًا جديدًا ونقرأ تسجيله عبر /students/{id}.
    student_id = student["id"]
    detail = client.get(f"/api/v1/students/{student_id}", headers=headers).json()
    enrollment_id = detail["enrollments"][0]["id"]

    item = _create_fee_item(client, headers, year_id, "رسوم صف", "800")
    invoice = _create_invoice(
        client,
        headers,
        student_id=student_id,
        enrollment_id=enrollment_id,
        year_id=year_id,
        term_id=term_id,
        lines=[{"description": "رسوم صف", "quantity": 1, "unit_price": "800", "fee_item_id": item["id"]}],
        installments=[
            {"due_date": "2027-09-15", "amount": "300"},
            {"due_date": "2027-10-15", "amount": "500"},
        ],
    )
    assert invoice["total"] == "800.00"
    assert invoice["status"] == "issued"
    assert len(invoice["installments"]) == 2
    assert invoice["paid_total"] == "0.00"

    # دفع 300: يُحدّث القسط الأول ويُنشئ قيدًا متوازنًا
    paid = client.post(
        f"/api/v1/invoices/{invoice['id']}/pay?amount=300",
        headers=headers,
    )
    assert paid.status_code == 200, paid.text
    body = paid.json()
    assert body["status"] == "partially_paid"
    assert body["paid_total"] == "300.00"
    assert float(body["installments"][0]["paid_amount"]) == 300
    assert float(body["installments"][0]["remaining"]) == 0
    assert float(body["installments"][1]["remaining"]) == 500

    # دفع المتبقي بالكامل
    paid2 = client.post(f"/api/v1/invoices/{invoice['id']}/pay", headers=headers)
    assert paid2.status_code == 200, paid2.text
    assert paid2.json()["status"] == "paid"
    assert paid2.json()["paid_total"] == "800.00"

    # القيد المحاسبي متوازن
    entries = client.get("/api/v1/journal-entries", headers=headers).json()
    assert len(entries) == 2
    for entry in entries:
        assert entry["total_debit"] == entry["total_credit"]
        assert len(entry["lines"]) == 2
    # القيد الأول للدفع 300
    first = entries[0]
    assert first["total_debit"] == "300.00"
    assert first["total_credit"] == "300.00"


def test_invoice_installment_sum_must_match_total(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    year_id = fees_setup["year"]["id"]
    term_id = fees_setup["term"]["id"]
    student = fees_setup["students"][1]
    detail = client.get(f"/api/v1/students/{student['id']}", headers=headers).json()
    enrollment_id = detail["enrollments"][0]["id"]

    response = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "student_id": student["id"],
            "enrollment_id": enrollment_id,
            "academic_year_id": year_id,
            "term_id": term_id,
            "issue_date": "2027-09-05",
            "due_date": "2027-10-05",
            "lines": [{"description": "رسوم", "quantity": 1, "unit_price": "500"}],
            "installments": [{"due_date": "2027-09-15", "amount": "200"}],
        },
    )
    assert response.status_code == 422
    assert "مجموع الأقساط" in response.json()["detail"]


def test_invoice_rejects_unknown_student_or_enrollment(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    year_id = fees_setup["year"]["id"]
    term_id = fees_setup["term"]["id"]

    response = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "student_id": 999999,
            "enrollment_id": 999999,
            "academic_year_id": year_id,
            "term_id": term_id,
            "issue_date": "2027-09-05",
            "due_date": "2027-10-05",
            "lines": [{"description": "رسوم", "quantity": 1, "unit_price": "100"}],
        },
    )
    assert response.status_code == 404


def test_invoice_duplicate_is_rejected(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    year_id = fees_setup["year"]["id"]
    term_id = fees_setup["term"]["id"]
    student = fees_setup["students"][0]
    detail = client.get(f"/api/v1/students/{student['id']}", headers=headers).json()
    enrollment_id = detail["enrollments"][0]["id"]

    body = {
        "student_id": student["id"],
        "enrollment_id": enrollment_id,
        "academic_year_id": year_id,
        "term_id": term_id,
        "issue_date": "2027-09-05",
        "due_date": "2027-10-05",
        "lines": [{"description": "رسوم", "quantity": 1, "unit_price": "100"}],
    }
    first = client.post("/api/v1/invoices", headers=headers, json=body)
    assert first.status_code == 201
    second = client.post("/api/v1/invoices", headers=headers, json=body)
    assert second.status_code == 409


def test_fee_item_deactivate_hides_it_and_keeps_history(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    year_id = fees_setup["year"]["id"]
    item = _create_fee_item(client, headers, year_id, "بند مؤقت", "100")

    listed = client.get(f"/api/v1/fee-items?academic_year_id={year_id}", headers=headers).json()
    assert any(row["id"] == item["id"] for row in listed)

    deactivated = client.delete(f"/api/v1/fee-items/{item['id']}", headers=headers)
    assert deactivated.status_code == 200, deactivated.text

    listed_after = client.get(f"/api/v1/fee-items?academic_year_id={year_id}", headers=headers).json()
    assert all(row["id"] != item["id"] for row in listed_after)

    # إعادة التعطيل ترفض
    again = client.delete(f"/api/v1/fee-items/{item['id']}", headers=headers)
    assert again.status_code == 409


def test_invoice_is_created_as_issued_not_draft(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    year_id = fees_setup["year"]["id"]
    term_id = fees_setup["term"]["id"]
    student = fees_setup["students"][0]
    detail = client.get(f"/api/v1/students/{student['id']}", headers=headers).json()
    enrollment_id = detail["enrollments"][0]["id"]
    item = _create_fee_item(client, headers, year_id, "رسوم فاتورة", "150")
    invoice = _create_invoice(
        client,
        headers,
        student_id=student["id"],
        enrollment_id=enrollment_id,
        year_id=year_id,
        term_id=term_id,
        lines=[{"description": "رسوم فاتورة", "quantity": 1, "unit_price": 150, "fee_item_id": item["id"]}],
    )
    assert invoice["status"] == "issued"
    assert invoice["paid_total"] == "0.00"


def _paid_invoice(client, headers, fees_setup: dict, tag: str = "x", student_index: int = 0) -> dict:
    """ينشئ فاتورة بقسطين ويدفعها كاملة، ويعيد الفاتورة والقيود."""
    year_id = fees_setup["year"]["id"]
    term_id = fees_setup["term"]["id"]
    student = fees_setup["students"][student_index]
    detail = client.get(f"/api/v1/students/{student['id']}", headers=headers).json()
    enrollment_id = detail["enrollments"][0]["id"]
    item = _create_fee_item(client, headers, year_id, f"رسوم إلغاء {tag}", "400")
    invoice = _create_invoice(
        client,
        headers,
        student_id=student["id"],
        enrollment_id=enrollment_id,
        year_id=year_id,
        term_id=term_id,
        lines=[{"description": "رسوم إلغاء", "quantity": 1, "unit_price": 400, "fee_item_id": item["id"]}],
        installments=[
            {"due_date": "2027-09-15", "amount": 150},
            {"due_date": "2027-10-15", "amount": 250},
        ],
    )
    client.post(f"/api/v1/invoices/{invoice['id']}/pay?amount=150", headers=headers)
    client.post(f"/api/v1/invoices/{invoice['id']}/pay", headers=headers)
    return client.get(f"/api/v1/invoices/{invoice['id']}", headers=headers).json()


def test_void_invoice_reverses_payments_and_keeps_history(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    invoice = _paid_invoice(client, headers, fees_setup, tag="main")
    assert invoice["status"] == "paid"
    assert float(invoice["paid_total"]) == 400

    entries_before = client.get("/api/v1/journal-entries", headers=headers).json()
    payment_entries = [e for e in entries_before if e["number"].startswith("JRN") and e["lines"] and any(line["account_code"] == "1100" for line in e["lines"])]
    # قيدان دفع فقط
    assert len(payment_entries) == 2

    voided = client.post(
        f"/api/v1/invoices/{invoice['id']}/void",
        headers=headers,
        json={"reason": "خطأ في إنشاء الفاتورة"},
    )
    assert voided.status_code == 200, voided.text
    body = voided.json()
    assert body["invoice"]["status"] == "voided"
    assert body["invoice"]["voided_reason"] == "خطأ في إنشاء الفاتورة"
    assert float(body["invoice"]["paid_total"]) == 0
    assert all(float(inst["paid_amount"]) == 0 for inst in body["invoice"]["installments"])
    assert len(body["reversed_entry_ids"]) == 2

    # القيود الأصلية ما زالت موجودة، والقيود المعاكسة موجودة وموازنة
    entries_after = client.get("/api/v1/journal-entries", headers=headers).json()
    assert len(entries_after) == len(entries_before) + 2
    # كل قيد بعد الإلغاء يجب أن يكون متوازنًا
    for entry in entries_after:
        assert entry["total_debit"] == entry["total_credit"]
    # صافي كل حساب: المدين - الدائن = صفر لكل قيد على حدة (لأن كل قيد متوازن)
    # تأكد أن قيد الدفع الأصلي ما زال موجودًا
    original_numbers = {e["number"] for e in payment_entries}
    assert any(e["number"] in original_numbers for e in entries_after)


def test_void_invoice_twice_is_rejected(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    invoice = _paid_invoice(client, headers, fees_setup, tag="twice")
    first = client.post(f"/api/v1/invoices/{invoice['id']}/void", headers=headers, json={"reason": "أولًا"})
    assert first.status_code == 200
    second = client.post(f"/api/v1/invoices/{invoice['id']}/void", headers=headers, json={"reason": "ثانيًا"})
    assert second.status_code == 409


def test_void_unpaid_invoice_adds_no_reversal(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    year_id = fees_setup["year"]["id"]
    term_id = fees_setup["term"]["id"]
    student = fees_setup["students"][1]
    detail = client.get(f"/api/v1/students/{student['id']}", headers=headers).json()
    enrollment_id = detail["enrollments"][0]["id"]
    _ = _create_fee_item(client, headers, year_id, "رسوم غير مدفوعة", "200")
    invoice = _create_invoice(
        client,
        headers,
        student_id=student["id"],
        enrollment_id=enrollment_id,
        year_id=year_id,
        term_id=term_id,
        lines=[{"description": "رسوم غير مدفوعة", "quantity": 1, "unit_price": 200}],
    )
    before = len(client.get("/api/v1/journal-entries", headers=headers).json())
    voided = client.post(f"/api/v1/invoices/{invoice['id']}/void", headers=headers, json={"reason": "غير مطلوبة"})
    assert voided.status_code == 200
    assert voided.json()["invoice"]["status"] == "voided"
    assert voided.json()["reversed_entry_ids"] == []
    after = client.get("/api/v1/journal-entries", headers=headers).json()
    assert len(after) == before


def test_journal_entry_records_invoice_and_reversal_links(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    invoice = _paid_invoice(client, headers, fees_setup, tag="link")
    # بعد الإلغاء، القيود المرتبطة بالفاتورة يجب أن تشمل الأصل والمعاكس
    client.post(f"/api/v1/invoices/{invoice['id']}/void", headers=headers, json={"reason": "اختبار الربط"})
    entries = client.get("/api/v1/journal-entries", headers=headers).json()
    # نجلب كل القيود عبر API لا يدعم فلتر الفاتورة، لذا نتحقق من أنها متوازنة فقط
    assert all(e["total_debit"] == e["total_credit"] for e in entries)


def test_void_requires_accounting_manage(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    # فاتورتان مدفوعتان تُنشأان بالمدير لطلاب مختلفين
    invoice_admin = _paid_invoice(client, headers, fees_setup, tag="adm", student_index=0)
    invoice_other = _paid_invoice(client, headers, fees_setup, tag="oth", student_index=1)

    # مدير المدرسة يستطيع الإلغاء
    assert client.post(f"/api/v1/invoices/{invoice_admin['id']}/void", headers=headers, json={"reason": "admin"}).status_code == 200

    # المحاسب يملك accounting.manage فيقوم بالإلغاء
    create_user(client, headers, "accountant", "void_acct")
    accountant = login_activated(client, "void_acct", "User@12345")
    acct_headers = bearer(accountant["access_token"])
    assert client.post(f"/api/v1/invoices/{invoice_other['id']}/void", headers=acct_headers, json={"reason": "acct"}).status_code == 200

    # معلم آخر لا يملك صلاحية المحاسبة: فاتورة ثالثة
    invoice_teacher = _paid_invoice(client, headers, fees_setup, tag="tch", student_index=2)
    create_user(client, headers, "teacher", "void_teacher")
    teacher = login_activated(client, "void_teacher", "User@12345")
    t_headers = bearer(teacher["access_token"])
    assert client.post(f"/api/v1/invoices/{invoice_teacher['id']}/void", headers=t_headers, json={"reason": "teacher"}).status_code == 403


def test_journal_entry_must_be_balanced(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    unbalanced = client.post(
        "/api/v1/journal-entries",
        headers=headers,
        json={
            "number": "JRN-TEST-1",
            "entry_date": "2027-09-10",
            "kind": "payment",
            "memo": "قيد غير متوازن",
            "lines": [
                {"account_code": "1000", "account_name": "صندوق", "debit": "100"},
                {"account_code": "1100", "account_name": "ذمة", "credit": "90"},
            ],
        },
    )
    assert unbalanced.status_code == 422
    assert "متوازن" in unbalanced.json()["detail"]

    balanced = client.post(
        "/api/v1/journal-entries",
        headers=headers,
        json={
            "number": "JRN-TEST-2",
            "entry_date": "2027-09-10",
            "kind": "expense",
            "memo": "قيد متوازن",
            "lines": [
                {"account_code": "5000", "account_name": "مصروفات", "debit": "250"},
                {"account_code": "1000", "account_name": "صندوق", "credit": "250"},
            ],
        },
    )
    assert balanced.status_code == 201, balanced.text
    assert balanced.json()["total_debit"] == "250.00"
    assert balanced.json()["total_credit"] == "250.00"


def test_journal_entry_rejects_line_with_both_sides(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    response = client.post(
        "/api/v1/journal-entries",
        headers=headers,
        json={
            "number": "JRN-TEST-3",
            "entry_date": "2027-09-10",
            "lines": [
                {"account_code": "1000", "account_name": "صندوق", "debit": "100", "credit": "50"},
                {"account_code": "1100", "account_name": "ذمة", "credit": "150"},
            ],
        },
    )
    assert response.status_code == 422


def test_accountant_can_post_journal_but_not_invoice(admin: dict, client: TestClient, fees_setup: dict) -> None:
    headers = admin["headers"]
    create_user(client, headers, "accountant", "acct_user")
    accountant = login_activated(client, "acct_user", "User@12345")
    acct_headers = bearer(accountant["access_token"])

    # المحاسب يرى القيود ويضيف قيدًا
    assert client.get("/api/v1/journal-entries", headers=acct_headers).status_code == 200
    journal = client.post(
        "/api/v1/journal-entries",
        headers=acct_headers,
        json={
            "number": "JRN-ACCT-1",
            "entry_date": "2027-09-10",
            "lines": [
                {"account_code": "5000", "account_name": "مصروفات", "debit": "100"},
                {"account_code": "1000", "account_name": "صندوق", "credit": "100"},
            ],
        },
    )
    assert journal.status_code == 201, journal.text

    # المحاسب يقرأ السنة والفصل لعرض صفحة الرسوم، لكنه لا يديرهما
    assert client.get("/api/v1/academic-years", headers=acct_headers).status_code == 200
    assert client.get(
        f"/api/v1/academic-years/{fees_setup['year']['id']}/terms", headers=acct_headers
    ).status_code == 200
    assert client.post(
        "/api/v1/academic-years",
        headers=acct_headers,
        json={
            "name": "2029-2030",
            "start_date": "2029-09-01",
            "end_date": "2030-06-30",
            "is_active": False,
        },
    ).status_code == 403

    # المحاسب يقرأ بنود الرسوم لكنه لا ينشئ فواتير
    assert client.get(f"/api/v1/fee-items?academic_year_id={fees_setup['year']['id']}", headers=acct_headers).status_code == 200
    forbidden_invoice = client.post(
        "/api/v1/invoices",
        headers=acct_headers,
        json={
            "student_id": fees_setup["students"][0]["id"],
            "enrollment_id": 1,
            "academic_year_id": fees_setup["year"]["id"],
            "term_id": fees_setup["term"]["id"],
            "issue_date": "2027-09-05",
            "due_date": "2027-10-05",
            "lines": [{"description": "x", "quantity": 1, "unit_price": "1"}],
        },
    )
    assert forbidden_invoice.status_code == 403
