from __future__ import annotations

from fastapi.testclient import TestClient

from tests.helpers import bearer, create_user, login_activated


def _headers(client: TestClient) -> dict:
    from tests.helpers import bootstrap

    return bearer(bootstrap(client)["access_token"])


def _create_expense(client: TestClient, headers: dict, amount: str = "250.00") -> dict:
    res = client.post(
        "/api/v1/expenses",
        headers=headers,
        json={
            "expense_date": "2026-12-01",
            "category": "نظافة",
            "description": "مواد تنظيف",
            "amount": amount,
            "payment_method": "cash",
            "beneficiary": "مورد",
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_expense_creates_balanced_journal_entry(client: TestClient) -> None:
    headers = _headers(client)
    expense = _create_expense(client, headers)
    assert expense["journal_entry_id"] is not None

    journals = client.get("/api/v1/journal-entries", headers=headers).json()
    entry = next(item for item in journals if item["id"] == expense["journal_entry_id"])
    assert entry["kind"] == "expense"
    assert float(entry["total_debit"]) == float(entry["total_credit"]) == 250.0
    by_code = {line["account_code"]: line for line in entry["lines"]}
    assert float(by_code["5100"]["debit"]) == 250.0
    assert float(by_code["1000"]["credit"]) == 250.0

    listed = client.get(
        "/api/v1/expenses",
        headers=headers,
        params={"from_date": "2026-12-01", "to_date": "2026-12-31"},
    )
    assert listed.status_code == 200, listed.text
    assert listed.headers.get("X-Total-Count") == "1"
    assert listed.json()[0]["id"] == expense["id"]

    # Future-dated expenses are rejected.
    future = client.post(
        "/api/v1/expenses",
        headers=headers,
        json={
            "expense_date": "2099-01-01",
            "category": "نظافة",
            "description": "مستقبلي",
            "amount": "10.00",
        },
    )
    assert future.status_code == 422


def test_expense_permissions(client: TestClient) -> None:
    headers = _headers(client)
    create_user(client, headers, "teacher", "exp_teacher")
    teacher_headers = bearer(login_activated(client, "exp_teacher", "User@12345")["access_token"])
    assert client.get("/api/v1/expenses", headers=teacher_headers).status_code == 403
    assert (
        client.post(
            "/api/v1/expenses",
            headers=teacher_headers,
            json={
                "expense_date": "2026-12-01",
                "category": "نظافة",
                "description": "بدون صلاحية",
                "amount": "10.00",
            },
        ).status_code
        == 403
    )

    create_user(client, headers, "accountant", "exp_accountant")
    acc_headers = bearer(login_activated(client, "exp_accountant", "User@12345")["access_token"])
    assert _create_expense(client, acc_headers)["amount"] == "250.00"


def test_trial_balance_and_ledger(client: TestClient) -> None:
    headers = _headers(client)
    _create_expense(client, headers, "250.00")
    manual = client.post(
        "/api/v1/journal-entries",
        headers=headers,
        json={
            "number": "JE-TB-1",
            "entry_date": "2026-12-02",
            "kind": "other",
            "memo": "قيد تجريبي",
            "lines": [
                {"account_code": "1000", "account_name": "صندوق البنك", "debit": "100", "credit": "0"},
                {"account_code": "1100", "account_name": "ذمة العملاء", "debit": "0", "credit": "100"},
            ],
        },
    )
    assert manual.status_code == 201, manual.text

    tb = client.get(
        "/api/v1/accounting/trial-balance",
        headers=headers,
        params={"from_date": "2026-12-01", "to_date": "2026-12-31"},
    )
    assert tb.status_code == 200, tb.text
    body = tb.json()
    assert float(body["total_debit"]) == float(body["total_credit"]) == 350.0
    rows = {row["account_code"]: row for row in body["rows"]}
    assert float(rows["5100"]["balance"]) == 250.0
    assert float(rows["1000"]["balance"]) == -150.0
    assert float(rows["1100"]["balance"]) == -100.0

    ledger = client.get(
        "/api/v1/accounting/ledger",
        headers=headers,
        params={"account_code": "1000", "from_date": "2026-12-01", "to_date": "2026-12-31"},
    )
    assert ledger.status_code == 200, ledger.text
    lbody = ledger.json()
    assert float(lbody["total_debit"]) == 100.0
    assert float(lbody["total_credit"]) == 250.0
    balances = [float(row["balance"]) for row in lbody["rows"]]
    assert balances == [-250.0, -150.0]

    assert (
        client.get(
            "/api/v1/accounting/trial-balance",
            headers=headers,
            params={"from_date": "2026-12-31", "to_date": "2026-12-01"},
        ).status_code
        == 422
    )

    create_user(client, headers, "teacher", "tb_teacher")
    teacher_headers = bearer(login_activated(client, "tb_teacher", "User@12345")["access_token"])
    assert client.get("/api/v1/accounting/trial-balance", headers=teacher_headers).status_code == 403
    assert (
        client.get(
            "/api/v1/accounting/ledger", headers=teacher_headers, params={"account_code": "1000"}
        ).status_code
        == 403
    )


def test_payroll_bonuses_and_attendance_deduction(client: TestClient) -> None:
    headers = _headers(client)
    staff = client.post(
        "/api/v1/staff",
        headers=headers,
        json={"full_name": "موظف اختبار", "employee_no": "EMP-9", "base_salary": 3000},
    )
    assert staff.status_code == 201, staff.text
    staff_id = staff.json()["id"]

    for day in ("2026-01-05", "2026-01-06"):
        saved = client.put(
            "/api/v1/hr/attendance",
            headers=headers,
            json={
                "attendance_date": day,
                "records": [{"staff_id": staff_id, "status": "absent"}],
            },
        )
        assert saved.status_code == 200, saved.text

    run = client.post(
        "/api/v1/hr/payroll-runs",
        headers=headers,
        json={"month": "2026-01"},
    )
    assert run.status_code == 201, run.text
    run_body = run.json()
    run_id = run_body["id"]
    item = run_body["items"][0]
    assert float(item["base_salary"]) == 3000.0
    assert float(item["deductions"]) == 200.0
    assert float(item["net"]) == 2800.0
    assert item["notes"] and "خصم غياب 2" in item["notes"]

    patched = client.patch(
        f"/api/v1/hr/payroll-runs/{run_id}/items/{item['id']}",
        headers=headers,
        json={"bonuses": "150.00"},
    )
    assert patched.status_code == 200, patched.text
    assert float(patched.json()["bonuses"]) == 150.0
    assert float(patched.json()["net"]) == 2950.0

    rejected = client.patch(
        f"/api/v1/hr/payroll-runs/{run_id}/items/{item['id']}",
        headers=headers,
        json={"deductions": "5000.00"},
    )
    assert rejected.status_code == 422

    approved = client.post(f"/api/v1/hr/payroll-runs/{run_id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    approved_body = approved.json()
    assert float(approved_body["total_net"]) == 2950.0
    journals = client.get("/api/v1/journal-entries", headers=headers).json()
    entry = next(row for row in journals if row["id"] == approved_body["journal_entry_id"])
    assert float(entry["total_debit"]) == float(entry["total_credit"]) == 2950.0

    # Attendance deduction can be disabled explicitly.
    saved = client.put(
        "/api/v1/hr/attendance",
        headers=headers,
        json={
            "attendance_date": "2026-02-03",
            "records": [{"staff_id": staff_id, "status": "absent"}],
        },
    )
    assert saved.status_code == 200, saved.text
    run2 = client.post(
        "/api/v1/hr/payroll-runs",
        headers=headers,
        json={"month": "2026-02", "apply_attendance": False},
    )
    assert run2.status_code == 201, run2.text
    assert float(run2.json()["items"][0]["deductions"]) == 0.0
