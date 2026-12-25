from __future__ import annotations

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import Invoice, JournalEntry

_NUMBER_LOCK_NAMESPACE = 424242
_BOOTSTRAP_LOCK_KEY = 0


def _is_postgres(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def acquire_advisory_lock(
    db: Session, key: int, *, namespace: int = _NUMBER_LOCK_NAMESPACE
) -> None:
    """Serialize a critical section across processes on PostgreSQL.

    The lock is transaction-scoped: it is released automatically on COMMIT or
    ROLLBACK. SQLite (used by the fast unit tests) has a single writer and
    ignores the call.
    """
    if _is_postgres(db):
        db.execute(
            text("SELECT pg_advisory_xact_lock(:ns, :key)"),
            {"ns": namespace, "key": key},
        )


def acquire_bootstrap_lock(db: Session) -> None:
    """Prevent two concurrent bootstrap requests from creating two schools."""
    acquire_advisory_lock(db, _BOOTSTRAP_LOCK_KEY)


def acquire_numbering_lock(db: Session, school_id: int) -> None:
    """Serialize invoice/journal numbering for one school until the transaction ends."""
    acquire_advisory_lock(db, school_id)


def _next_sequence(last: str | None) -> int:
    if not last:
        return 1
    try:
        return int(str(last).rsplit("-", 1)[-1]) + 1
    except ValueError:
        return 1


def _last_invoice_number(db: Session, school_id: int, prefix: str) -> str | None:
    return db.scalar(
        select(Invoice.number)
        .where(
            Invoice.school_id == school_id,
            Invoice.number.like(prefix + "%"),
        )
        .order_by(func.length(Invoice.number).desc(), Invoice.number.desc())
        .limit(1)
    )


def allocate_invoice_numbers(
    db: Session,
    school_id: int,
    year_id: int,
    term_id: int,
    count: int,
    *,
    lock: bool = True,
) -> list[str]:
    """Reserve ``count`` consecutive invoice numbers for (year, term).

    The advisory lock must be held until the invoices are inserted and the
    transaction committed, otherwise another transaction can allocate the same
    numbers. Pass ``lock=False`` when the caller already acquired the numbering
    lock for the current transaction.
    """
    if count <= 0:
        return []
    if lock:
        acquire_numbering_lock(db, school_id)
    prefix = f"INV-{year_id}-{term_id}-"
    last = _last_invoice_number(db, school_id, prefix)
    start = _next_sequence(last)
    return [f"{prefix}{start + index:04d}" for index in range(count)]


def next_invoice_number(db: Session, school_id: int, year_id: int, term_id: int) -> str:
    """Return the next invoice number for (year, term), safe under concurrency.

    Must be called inside the same transaction that inserts the invoice so the
    advisory lock is held until the new row is committed.
    """
    return allocate_invoice_numbers(db, school_id, year_id, term_id, 1)[0]


def next_journal_number(db: Session, school_id: int) -> str:
    """Return the next journal entry number for the school, safe under concurrency."""
    acquire_numbering_lock(db, school_id)
    last = db.scalar(
        select(JournalEntry.number)
        .where(JournalEntry.school_id == school_id)
        .order_by(func.length(JournalEntry.number).desc(), JournalEntry.number.desc())
        .limit(1)
    )
    return f"JRN-{_next_sequence(last):06d}"
