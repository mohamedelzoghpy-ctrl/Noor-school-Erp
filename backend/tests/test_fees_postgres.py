"""Integration tests against a real PostgreSQL database.

They exercise the memo-based backfill and the atomicity of the void operation.
They skip when PostgreSQL is not reachable, so the fast SQLite suite stays
green everywhere.

Each test uses its own throwaway database, runs the real Alembic migrations,
and drops it afterwards.
"""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import Any, Callable, Iterator, List

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401  (registers all models on Base.metadata)
from alembic import command
from alembic.config import Config
from app.core.config import get_settings
from app.db.session import get_db
from app.main import app
from tests.helpers import bearer, bootstrap, login

ADMIN_URL = os.environ.get("ITEST_ADMIN_URL", "postgresql+psycopg://school_erp:school_erp@db:5432/postgres")
APP_URL = os.environ.get("ITEST_APP_URL", "postgresql+psycopg://school_erp:school_erp@db:5432/school_erp_itest")
TEST_DB_NAME = os.environ.get("ITEST_DB_NAME", "school_erp_itest")
ALEMBIC_INI = os.environ.get("ALEMBIC_CONFIG", "/app/alembic.ini")

# Same UPDATE as migration 0008 uses to link legacy payment rows:
# only inside the same school, and only when the number is unique there.
BACKFILL_SQL = """
UPDATE journal_entries AS je
SET invoice_id = i.id
FROM invoices AS i
WHERE je.invoice_id IS NULL
  AND je.kind = 'payment'
  AND i.school_id = je.school_id
  AND je.memo = 'دفع فاتورة ' || i.number
  AND (
      SELECT COUNT(*) FROM invoices AS dup
      WHERE dup.school_id = i.school_id AND dup.number = i.number
  ) = 1
"""


def _admin_conn(sql: str) -> None:
    engine = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT", future=True)
    try:
        with engine.connect() as conn:
            conn.execute(text(sql))
    finally:
        engine.dispose()


def _recreate_db() -> None:
    _admin_conn(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}" WITH (FORCE)')
    _admin_conn(f'CREATE DATABASE "{TEST_DB_NAME}"')


def _drop_db() -> None:
    _admin_conn(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}" WITH (FORCE)')


def _alembic_upgrade(revision: str) -> None:
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = APP_URL
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        command.upgrade(Config(ALEMBIC_INI), revision)
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        get_settings.cache_clear()


@pytest.fixture(scope="module")
def pg_ready() -> bool:
    try:
        with create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT", future=True).connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def _db_at(revision: str, pg_ready: bool) -> Iterator[str]:
    if not pg_ready:
        pytest.skip("PostgreSQL is not available for integration tests")
    _recreate_db()
    _alembic_upgrade(revision)
    yield APP_URL
    _drop_db()


@pytest.fixture()
def test_db(pg_ready: bool) -> Iterator[str]:
    """Create a fresh database, run migrations to head, and clean it up."""
    yield from _db_at("head", pg_ready)


@pytest.fixture()
def db_url_0007(pg_ready: bool) -> Iterator[str]:
    """A fresh database migrated only to 0007 (no invoice_id column)."""
    yield from _db_at("0007_fees_accounting", pg_ready)


@pytest.fixture()
def pg_engine(test_db: str) -> Iterator[Any]:
    engine = create_engine(test_db, future=True)
    yield engine
    engine.dispose()


@pytest.fixture()
def engine_0007(db_url_0007: str) -> Iterator[Any]:
    engine = create_engine(db_url_0007, future=True)
    yield engine
    engine.dispose()


@contextmanager
def _client_for(engine: Any) -> Iterator[TestClient]:
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)

    def override_get_db() -> Iterator[Session]:
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture()
def pg_client(pg_engine: Any) -> Iterator[TestClient]:
    with _client_for(pg_engine) as client:
        yield client


@pytest.fixture()
def client_0007(engine_0007: Any) -> Iterator[TestClient]:
    with _client_for(engine_0007) as client:
        yield client


def _one(engine: Any, sql: str, params: dict | None = None) -> Any:
    with engine.connect() as conn:
        return conn.execute(text(sql), params or {}).scalar()


def _rows(engine: Any, sql: str, params: dict | None = None) -> list[tuple]:
    with engine.connect() as conn:
        return conn.execute(text(sql), params or {}).all()


def _bootstrap(client: TestClient) -> dict:
    data = bootstrap(client)
    return {"headers": bearer(data["access_token"])}


def _create_second_school(engine: Any) -> int:
    """Add a second school with its admin (bootstrap only works once)."""
    from app.services.setup import create_school_with_admin

    with Session(engine) as session:
        school, _ = create_school_with_admin(
            session,
            school_name="مدرسة ثانية",
            school_code="SECOND",
            admin_username="admin2",
            admin_password="Admin@12345",
            admin_full_name="مدير ثان",
        )
        session.commit()
        return school.id


def _raw_invoice(conn: Any, school_id: int, basics: dict, number: str) -> int:
    """Insert a legacy paid invoice with one line and one installment."""
    invoice_id = conn.execute(
        text(
            "INSERT INTO invoices "
            "(school_id, student_id, enrollment_id, academic_year_id, term_id, "
            " number, issue_date, due_date, status) "
            "VALUES (:sid, :stu, :enr, :yr, :term, :num, "
            "'2027-09-05', '2027-10-05', 'paid') RETURNING id"
        ),
        {"sid": school_id, "stu": basics["student_id"], "enr": basics["enrollment_id"],
         "yr": basics["year_id"], "term": basics["term_id"], "num": number},
    ).scalar_one()
    conn.execute(
        text(
            "INSERT INTO invoice_lines "
            "(invoice_id, fee_item_id, description, quantity, unit_price) "
            "VALUES (:iid, :fid, 'رسوم قديم', 1, 500)"
        ),
        {"iid": invoice_id, "fid": basics["fee_item_id"]},
    )
    conn.execute(
        text(
            "INSERT INTO installments "
            "(school_id, invoice_id, seq, due_date, amount, paid_amount) "
            "VALUES (:sid, :iid, 1, '2027-09-15', 500, 500)"
        ),
        {"sid": school_id, "iid": invoice_id},
    )
    return invoice_id


def _raw_payment(conn: Any, school_id: int, number: str, memo: str) -> int:
    """Insert an orphan payment entry (no invoice_id) with one debit and one credit line."""
    entry_id = conn.execute(
        text(
            "INSERT INTO journal_entries (school_id, number, entry_date, kind, memo) "
            "VALUES (:sid, :num, CURRENT_DATE, 'payment', :memo) RETURNING id"
        ),
        {"sid": school_id, "num": number, "memo": memo},
    ).scalar_one()
    conn.execute(
        text(
            "INSERT INTO journal_lines "
            "(entry_id, account_code, account_name, debit, credit) "
            "VALUES (:eid, '1000', 'صندوق', 100, 0), "
            "(:eid, '1100', 'ذمة', 0, 100)"
        ),
        {"eid": entry_id},
    )
    return entry_id


def _post(client: TestClient, headers: dict, path: str, body: dict) -> dict:
    response = client.post(path, headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _create_basics(client: TestClient, headers: dict, tag: str) -> dict:
    year = _post(
        client, headers, "/api/v1/academic-years",
        {"name": f"2027-2028-{tag}", "start_date": "2027-09-01",
         "end_date": "2028-06-30", "is_active": True},
    )
    term = _post(
        client, headers, f"/api/v1/academic-years/{year['id']}/terms",
        {"name": "الفصل الأول", "seq": 1, "start_date": "2027-09-01",
         "end_date": "2027-12-31", "weight": 100},
    )
    level = _post(client, headers, "/api/v1/grade-levels", {"name": f"الصف {tag}", "seq": 1})
    section = _post(
        client, headers, "/api/v1/sections",
        {"academic_year_id": year["id"], "grade_level_id": level["id"], "name": "أ"},
    )
    student = _post(client, headers, "/api/v1/students", {"full_name": f"طالب {tag}"})
    client.post(
        "/api/v1/enrollments",
        headers=headers,
        json={"student_id": student["id"], "academic_year_id": year["id"],
              "section_id": section["id"]},
    )
    enrollment = client.get(f"/api/v1/students/{student['id']}", headers=headers).json()["enrollments"][0]
    item = _post(
        client, headers, "/api/v1/fee-items",
        {"academic_year_id": year["id"], "name": f"رسوم {tag}", "amount": "500"},
    )
    return {
        "year_id": year["id"], "term_id": term["id"], "student_id": student["id"],
        "enrollment_id": enrollment["id"], "fee_item_id": item["id"], "item_name": f"رسوم {tag}",
    }


def _make_paid_invoice(client: TestClient, headers: dict, tag: str) -> dict:
    basics = _create_basics(client, headers, tag)
    body = {
        "student_id": basics["student_id"],
        "enrollment_id": basics["enrollment_id"],
        "academic_year_id": basics["year_id"],
        "term_id": basics["term_id"],
        "issue_date": "2027-09-05",
        "due_date": "2027-10-05",
        "lines": [{"description": basics["item_name"], "quantity": 1, "unit_price": 500,
                   "fee_item_id": basics["fee_item_id"]}],
        "installments": [{"due_date": "2027-09-15", "amount": 200},
                        {"due_date": "2027-10-15", "amount": 300}],
    }
    invoice = _post(client, headers, "/api/v1/invoices", body)
    client.post(f"/api/v1/invoices/{invoice['id']}/pay?amount=200", headers=headers)
    client.post(f"/api/v1/invoices/{invoice['id']}/pay", headers=headers)
    return client.get(f"/api/v1/invoices/{invoice['id']}", headers=headers).json()


def test_migration_backfill_links_orphan_payment(client_0007: TestClient, engine_0007: Any) -> None:
    """The real 0008 migration links legacy payment rows by memo, then void reverses them."""
    headers = _bootstrap(client_0007)["headers"]
    basics = _create_basics(client_0007, headers, "old")
    school_id = _one(engine_0007, "SELECT id FROM schools LIMIT 1")

    # Raw legacy rows: an invoice and two orphan payment entries with the old
    # memo built from the invoice number.
    with engine_0007.begin() as conn:
        invoice_id = _raw_invoice(conn, school_id, basics, "INV-LEGACY-1")
        _raw_payment(conn, school_id, "JRN-900001", "دفع فاتورة INV-LEGACY-1")
        _raw_payment(conn, school_id, "JRN-900002", "دفع فاتورة INV-LEGACY-1")

    # Upgrade to head: this runs the real 0008 backfill.
    _alembic_upgrade("head")

    linked = _rows(
        engine_0007,
        "SELECT invoice_id FROM journal_entries "
        "WHERE number IN ('JRN-900001', 'JRN-900002') ORDER BY number",
    )
    assert [row[0] for row in linked] == [invoice_id, invoice_id]

    # Voiding reverses both linked payments.
    voided = client_0007.post(
        f"/api/v1/invoices/{invoice_id}/void",
        headers=headers,
        json={"reason": "إلغاء بعد الترحيل"},
    )
    assert voided.status_code == 200, voided.text
    body = voided.json()
    assert len(body["reversed_entry_ids"]) == 2
    assert float(body["invoice"]["paid_total"]) == 0


def test_backfill_links_only_within_same_school(
    client_0007: TestClient, engine_0007: Any
) -> None:
    """Two schools with the same invoice number: each payment links to its own school's invoice."""
    headers_a = _bootstrap(client_0007)["headers"]
    basics_a = _create_basics(client_0007, headers_a, "a")
    school_a = _one(engine_0007, "SELECT id FROM schools WHERE code = 'NOOR'")

    school_b = _create_second_school(engine_0007)
    token_b = login(client_0007, "admin2", "Admin@12345", school_code="SECOND")["access_token"]
    headers_b = bearer(token_b)
    basics_b = _create_basics(client_0007, headers_b, "b")

    with engine_0007.begin() as conn:
        invoice_a = _raw_invoice(conn, school_a, basics_a, "INV-SHARED")
        invoice_b = _raw_invoice(conn, school_b, basics_b, "INV-SHARED")
        entry_a = _raw_payment(conn, school_a, "JRN-900001", "دفع فاتورة INV-SHARED")
        entry_b = _raw_payment(conn, school_b, "JRN-900001", "دفع فاتورة INV-SHARED")

    _alembic_upgrade("head")

    linked_a = _one(engine_0007, "SELECT invoice_id FROM journal_entries WHERE id = :id", {"id": entry_a})
    linked_b = _one(engine_0007, "SELECT invoice_id FROM journal_entries WHERE id = :id", {"id": entry_b})
    assert linked_a == invoice_a
    assert linked_b == invoice_b
    assert linked_a != invoice_b and linked_b != invoice_a


def test_backfill_skips_ambiguous_duplicate_invoice_numbers(
    client_0007: TestClient, engine_0007: Any
) -> None:
    """A payment whose memo matches two invoices in the same school stays unlinked."""
    headers = _bootstrap(client_0007)["headers"]
    school_id = _one(engine_0007, "SELECT id FROM schools WHERE code = 'NOOR'")
    dup_basics_1 = _create_basics(client_0007, headers, "d1")
    dup_basics_2 = _create_basics(client_0007, headers, "d2")
    ok_basics = _create_basics(client_0007, headers, "ok")

    with engine_0007.begin() as conn:
        _raw_invoice(conn, school_id, dup_basics_1, "INV-DUP")
        _raw_invoice(conn, school_id, dup_basics_2, "INV-DUP")
        ok_invoice = _raw_invoice(conn, school_id, ok_basics, "INV-OK")
        dup_entry = _raw_payment(conn, school_id, "JRN-900001", "دفع فاتورة INV-DUP")
        ok_entry = _raw_payment(conn, school_id, "JRN-900002", "دفع فاتورة INV-OK")

    _alembic_upgrade("head")

    assert _one(
        engine_0007, "SELECT invoice_id FROM journal_entries WHERE id = :id", {"id": dup_entry}
    ) is None
    assert _one(
        engine_0007, "SELECT invoice_id FROM journal_entries WHERE id = :id", {"id": ok_entry}
    ) == ok_invoice


def test_backfill_links_legacy_payments_by_memo_and_void_reverses(
    pg_client: TestClient, pg_engine: Any
) -> None:
    """The 0008 backfill links legacy payments by memo, and void reverses them."""
    headers = _bootstrap(pg_client)["headers"]
    invoice = _make_paid_invoice(pg_client, headers, "old")

    # Simulate legacy rows: no invoice_id and the old memo built from the
    # invoice number, which is what the 0008 backfill matches on.
    with Session(pg_engine) as session:
        entries = session.execute(
            text("SELECT id FROM journal_entries WHERE invoice_id = :iid AND kind = 'payment'"),
            {"iid": invoice["id"]},
        ).all()
        assert len(entries) == 2
        for (entry_id,) in entries:
            session.execute(
                text(
                    "UPDATE journal_entries SET invoice_id = NULL, "
                    "memo = 'دفع فاتورة ' || :number WHERE id = :id"
                ),
                {"id": entry_id, "number": invoice["number"]},
            )
        session.commit()

    with pg_engine.begin() as conn:
        conn.execute(text(BACKFILL_SQL))

    linked = _rows(
        pg_engine,
        "SELECT invoice_id FROM journal_entries WHERE kind = 'payment' AND invoice_id = :iid",
        {"iid": invoice["id"]},
    )
    assert [row[0] for row in linked] == [invoice["id"], invoice["id"]]

    voided = pg_client.post(
        f"/api/v1/invoices/{invoice['id']}/void",
        headers=headers,
        json={"reason": "إلغاء بيانات قديمة"},
    )
    assert voided.status_code == 200, voided.text
    body = voided.json()
    assert body["invoice"]["status"] == "voided"
    assert float(body["invoice"]["paid_total"]) == 0
    assert len(body["reversed_entry_ids"]) == 2
    assert all(float(inst["paid_amount"]) == 0 for inst in body["invoice"]["installments"])

    entries = _rows(
        pg_engine,
        "SELECT kind, invoice_id, reversal_of_id FROM journal_entries WHERE invoice_id = :iid",
        {"iid": invoice["id"]},
    )
    assert sum(1 for row in entries if row[0] == "payment") == 2
    reversals = [row for row in entries if row[0] == "reversal"]
    assert len(reversals) == 2
    for _, inv_id, original_id in reversals:
        assert inv_id == invoice["id"]
        assert original_id is not None


def test_void_commits_reversals_and_audit_together(
    pg_client: TestClient, pg_engine: Any
) -> None:
    """If the void transaction fails, reversals and the audit row roll back together."""
    headers = _bootstrap(pg_client)["headers"]
    invoice = _make_paid_invoice(pg_client, headers, "atomic")

    before_entries = _one(pg_engine, "SELECT COUNT(*) FROM journal_entries")
    before_audit = _one(pg_engine, "SELECT COUNT(*) FROM audit_logs")

    # Force the endpoint's commit to fail after the reversals and the audit row
    # are added to the session, simulating a failure at commit time.
    original_commit = Session.commit
    failure = {"done": False}

    def failing_commit(self: Session) -> None:
        if failure["done"]:
            return original_commit(self)
        failure["done"] = True
        raise RuntimeError("simulated commit failure")

    Session.commit = failing_commit
    try:
        response = pg_client.post(
            f"/api/v1/invoices/{invoice['id']}/void",
            headers=headers,
            json={"reason": "فشل مقصود"},
        )
    finally:
        Session.commit = original_commit

    assert response.status_code >= 400
    assert _one(pg_engine, "SELECT COUNT(*) FROM journal_entries") == before_entries
    assert _one(pg_engine, "SELECT COUNT(*) FROM audit_logs") == before_audit
    assert _one(
        pg_engine,
        "SELECT COUNT(*) FROM journal_entries WHERE invoice_id = :iid AND kind = 'reversal'",
        {"iid": invoice["id"]},
    ) == 0
    assert _one(
        pg_engine,
        "SELECT COUNT(*) FROM audit_logs WHERE entity = 'invoice' AND action = 'void' "
        "AND entity_id = CAST(:iid AS text)",
        {"iid": invoice["id"]},
    ) == 0

    invoice_now = pg_client.get(f"/api/v1/invoices/{invoice['id']}", headers=headers).json()
    assert invoice_now["status"] == "paid"
    assert invoice_now["voided_at"] is None


# ================================================================ concurrency (row locks + numbering)
def _run_concurrently(funcs: List[Callable[[], Any]]) -> List[Any]:
    """Start every callable at the same instant and return their results in order."""
    barrier = threading.Barrier(len(funcs))

    def run(func: Callable[[], Any]) -> Any:
        barrier.wait(timeout=10)
        return func()

    with ThreadPoolExecutor(max_workers=len(funcs)) as pool:
        futures = [pool.submit(run, func) for func in funcs]
        return [future.result(timeout=60) for future in futures]


def _add_student(client: TestClient, headers: dict, basics: dict, name: str) -> dict:
    """Add another student enrolled in the same section as ``basics``."""
    student = _post(client, headers, "/api/v1/students", {"full_name": name})
    first = client.get(f"/api/v1/students/{basics['student_id']}", headers=headers).json()
    section_id = first["enrollments"][0]["section_id"]
    client.post(
        "/api/v1/enrollments",
        headers=headers,
        json={
            "student_id": student["id"],
            "academic_year_id": basics["year_id"],
            "section_id": section_id,
        },
    )
    enrollment = client.get(f"/api/v1/students/{student['id']}", headers=headers).json()[
        "enrollments"
    ][0]
    return {"student_id": student["id"], "enrollment_id": enrollment["id"]}


def _invoice_payload(basics: dict, student: dict, *, with_installments: bool = True) -> dict:
    body = {
        "student_id": student["student_id"],
        "enrollment_id": student["enrollment_id"],
        "academic_year_id": basics["year_id"],
        "term_id": basics["term_id"],
        "issue_date": "2027-09-05",
        "due_date": "2027-10-05",
        "lines": [
            {
                "description": basics["item_name"],
                "quantity": 1,
                "unit_price": 500,
                "fee_item_id": basics["fee_item_id"],
            }
        ],
    }
    if with_installments:
        body["installments"] = [
            {"due_date": "2027-09-15", "amount": 200},
            {"due_date": "2027-10-15", "amount": 300},
        ]
    return body


def test_concurrent_invoice_creation_allocates_unique_numbers(
    pg_client: TestClient, pg_engine: Any
) -> None:
    """Parallel invoice creations in one school never share a number."""
    headers = _bootstrap(pg_client)["headers"]
    basics = _create_basics(pg_client, headers, "num")
    students = [_add_student(pg_client, headers, basics, f"طالب {i}") for i in range(4)]

    def create(student: dict) -> Any:
        return pg_client.post("/api/v1/invoices", headers=headers, json=_invoice_payload(basics, student))

    responses = _run_concurrently([lambda st=st: create(st) for st in students])
    assert [response.status_code for response in responses] == [201, 201, 201, 201], [
        response.text for response in responses
    ]
    numbers = sorted(response.json()["number"] for response in responses)
    prefix = f"INV-{basics['year_id']}-{basics['term_id']}-"
    assert numbers == [f"{prefix}{i:04d}" for i in range(1, 5)]
    assert _one(pg_engine, "SELECT COUNT(DISTINCT number) FROM invoices") == 4


def test_concurrent_manual_payments_never_overpay(
    pg_client: TestClient, pg_engine: Any
) -> None:
    """Eight 100 payments race for a 500 invoice: exactly five apply."""
    headers = _bootstrap(pg_client)["headers"]
    basics = _create_basics(pg_client, headers, "race")
    invoice = _post(
        pg_client,
        headers,
        "/api/v1/invoices",
        _invoice_payload(basics, {"student_id": basics["student_id"], "enrollment_id": basics["enrollment_id"]}),
    )

    def pay() -> Any:
        return pg_client.post(f"/api/v1/invoices/{invoice['id']}/pay?amount=100", headers=headers)

    responses = _run_concurrently([pay] * 8)
    statuses = [response.status_code for response in responses]
    assert statuses.count(200) == 5, [(r.status_code, r.text) for r in responses]
    assert statuses.count(422) == 3, [(r.status_code, r.text) for r in responses]

    final = pg_client.get(f"/api/v1/invoices/{invoice['id']}", headers=headers).json()
    assert float(final["paid_total"]) == 500
    assert final["status"] == "paid"
    assert sum(float(inst["paid_amount"]) for inst in final["installments"]) == 500

    entries = _rows(
        pg_engine,
        "SELECT number FROM journal_entries WHERE invoice_id = :iid AND kind = 'payment' ORDER BY number",
        {"iid": invoice["id"]},
    )
    assert [row[0] for row in entries] == [f"JRN-{i:06d}" for i in range(1, 6)]


def test_concurrent_void_is_applied_once(pg_client: TestClient, pg_engine: Any) -> None:
    """Four concurrent void requests: one wins, the rest get 409."""
    headers = _bootstrap(pg_client)["headers"]
    invoice = _make_paid_invoice(pg_client, headers, "voidrace")

    def void() -> Any:
        return pg_client.post(
            f"/api/v1/invoices/{invoice['id']}/void",
            headers=headers,
            json={"reason": "إلغاء متزامن"},
        )

    responses = _run_concurrently([void] * 4)
    statuses = sorted(response.status_code for response in responses)
    assert statuses == [200, 409, 409, 409], [(r.status_code, r.text) for r in responses]

    reversals = _one(
        pg_engine,
        "SELECT COUNT(*) FROM journal_entries WHERE invoice_id = :iid AND kind = 'reversal'",
        {"iid": invoice["id"]},
    )
    assert reversals == 2
    void_audits = _one(
        pg_engine,
        "SELECT COUNT(*) FROM audit_logs WHERE entity = 'invoice' AND action = 'void' "
        "AND entity_id = CAST(:iid AS text)",
        {"iid": invoice["id"]},
    )
    assert void_audits == 1


def test_concurrent_payment_webhooks_are_idempotent(
    pg_client: TestClient, pg_engine: Any
) -> None:
    """Duplicate webhook deliveries for one payment apply it only once."""
    headers = _bootstrap(pg_client)["headers"]
    basics = _create_basics(pg_client, headers, "hook")
    invoice = _post(
        pg_client,
        headers,
        "/api/v1/invoices",
        _invoice_payload(basics, {"student_id": basics["student_id"], "enrollment_id": basics["enrollment_id"]}),
    )
    school_id = _one(pg_engine, "SELECT id FROM schools LIMIT 1")
    ref = "pay_race_0001"
    with pg_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO payments (school_id, invoice_id, amount, currency, provider, "
                "provider_ref, status) VALUES (:sid, :iid, 500, 'EGP', 'mock', :ref, 'pending')"
            ),
            {"sid": school_id, "iid": invoice["id"], "ref": ref},
        )

    webhook_secret = get_settings().payment_webhook_secret or ""

    def deliver() -> Any:
        return pg_client.post(
            "/api/v1/payments/webhook",
            headers={"X-Webhook-Secret": webhook_secret},
            json={
                "provider_ref": ref,
                "event": "payment.succeeded",
                "amount": "500.00",
                "currency": "EGP",
                "provider": "mock",
            },
        )

    responses = _run_concurrently([deliver] * 5)
    assert [response.status_code for response in responses] == [200] * 5, [
        response.text for response in responses
    ]
    assert all(response.json()["status"] == "completed" for response in responses)

    final = pg_client.get(f"/api/v1/invoices/{invoice['id']}", headers=headers).json()
    assert float(final["paid_total"]) == 500
    assert final["status"] == "paid"
    assert _one(
        pg_engine,
        "SELECT COUNT(*) FROM journal_entries WHERE invoice_id = :iid AND kind = 'payment'",
        {"iid": invoice["id"]},
    ) == 1


def test_concurrent_bootstrap_creates_one_school(pg_client: TestClient, pg_engine: Any) -> None:
    """Two simultaneous bootstrap requests: one creates the school, the other gets 409."""
    from tests.helpers import BOOTSTRAP_PAYLOAD

    def boot() -> Any:
        return pg_client.post("/api/v1/auth/bootstrap", json=BOOTSTRAP_PAYLOAD)

    responses = _run_concurrently([boot, boot])
    statuses = sorted(response.status_code for response in responses)
    assert statuses == [201, 409], [(r.status_code, r.text) for r in responses]
    assert _one(pg_engine, "SELECT COUNT(*) FROM schools") == 1


def test_concurrent_payroll_approve_posts_one_journal(
    pg_client: TestClient, pg_engine: Any
) -> None:
    """Approving the same payroll run concurrently posts exactly one journal entry."""
    headers = _bootstrap(pg_client)["headers"]
    staff = pg_client.post(
        "/api/v1/staff",
        headers=headers,
        json={
            "full_name": "موظف الرواتب",
            "employee_no": "EMP-1",
            "job_title": "أخصائي",
            "base_salary": 1000,
        },
    )
    assert staff.status_code == 201, staff.text
    run = pg_client.post("/api/v1/hr/payroll-runs", headers=headers, json={"month": "2026-12"})
    assert run.status_code == 201, run.text
    run_id = run.json()["id"]
    assert run.json()["items"]

    def approve() -> Any:
        return pg_client.post(f"/api/v1/hr/payroll-runs/{run_id}/approve", headers=headers)

    responses = _run_concurrently([approve] * 4)
    statuses = sorted(response.status_code for response in responses)
    assert statuses == [200, 409, 409, 409], [(r.status_code, r.text) for r in responses]
    assert _one(
        pg_engine,
        "SELECT COUNT(*) FROM journal_entries WHERE kind = 'payroll'",
    ) == 1
    assert _one(
        pg_engine,
        "SELECT COUNT(*) FROM journal_entries WHERE kind = 'payroll' AND number = 'JRN-000001'",
    ) == 1
