from __future__ import annotations

import hmac
import uuid
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.time import school_today
from app.models import Installment, Invoice, JournalEntry, JournalLine, Payment, User
from app.services.audit import record_audit
from app.services.numbering import next_journal_number


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def invoice_paid_total(invoice: Invoice) -> Decimal:
    return money(sum((item.paid_amount for item in invoice.installments), Decimal("0")))


def invoice_total(invoice: Invoice) -> Decimal:
    return money(sum((line.quantity * line.unit_price for line in invoice.lines), Decimal("0")))


def lock_invoice_and_installments(db: Session, school_id: int, invoice_id: int) -> Optional[Invoice]:
    """Load the invoice and its installments with row locks (PostgreSQL FOR UPDATE).

    Every code path that changes an invoice's paid amounts must take this lock
    first so concurrent payments, voids and webhooks are serialized.
    """
    invoice = db.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.school_id == school_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if invoice is None:
        return None
    db.scalars(
        select(Installment)
        .where(Installment.invoice_id == invoice.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    return invoice


def create_checkout(
    db: Session,
    *,
    school_id: int,
    invoice: Invoice,
    user: User,
    amount: Optional[Decimal] = None,
) -> Payment:
    settings = get_settings()
    total = invoice_total(invoice)
    paid = invoice_paid_total(invoice)
    remaining = money(total - paid)
    if remaining <= 0:
        raise ValueError("لا يوجد مبلغ مستحق على هذه الفاتورة")
    pay_amount = money(amount) if amount is not None else remaining
    if pay_amount <= 0 or pay_amount > remaining:
        raise ValueError("مبلغ الدفع غير صالح")

    if not online_payment_enabled():
        raise ValueError("الدفع الإلكتروني غير متاح حاليًا؛ يرجى السداد في المدرسة")

    provider = "mock"
    ref = f"pay_{uuid.uuid4().hex[:20]}"
    # mock: the portal completes the payment with an authenticated POST to
    # /portal/payments/{ref}/mock-complete. Real providers would return their URL here.
    checkout_url = None

    payment = Payment(
        school_id=school_id,
        invoice_id=invoice.id,
        amount=pay_amount,
        currency=(settings.payment_currency or "EGP").strip().upper() or "EGP",
        provider=provider,
        provider_ref=ref,
        status="pending",
        checkout_url=checkout_url,
        created_by=user.id,
    )
    db.add(payment)
    db.flush()
    record_audit(
        db,
        school_id=school_id,
        user_id=user.id,
        action="create",
        entity="payment",
        entity_id=str(payment.id),
        after={"invoice_id": invoice.id, "amount": str(pay_amount), "provider": provider, "status": "pending"},
    )
    return payment


def _assert_balanced(entry: JournalEntry) -> None:
    debit = sum((line.debit for line in entry.lines), Decimal("0"))
    credit = sum((line.credit for line in entry.lines), Decimal("0"))
    if money(debit) != money(credit):
        raise ValueError("القيد المحاسبي غير متوازن")
    for line in entry.lines:
        if line.debit > 0 and line.credit > 0:
            raise ValueError("سطر القيد غير صالح")


def _apply_status(invoice: Invoice) -> None:
    total = invoice_total(invoice)
    paid = invoice_paid_total(invoice)
    if paid <= 0:
        invoice.status = "issued"
    elif paid >= total:
        invoice.status = "paid"
    else:
        invoice.status = "partially_paid"


def confirm_payment(
    db: Session,
    *,
    payment: Payment,
    actor_user_id: Optional[int],
) -> Payment:
    """يؤكد دفعًا معلقًا ويطبّقه على الفاتورة (idempotent)."""
    # Lock the payment row first: concurrent webhooks for the same payment wait
    # here, then observe status == completed and return without double-applying.
    locked_payment = db.scalar(
        select(Payment)
        .where(Payment.id == payment.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if locked_payment is not None:
        payment = locked_payment
    if payment.status == "completed":
        return payment
    if payment.status == "failed":
        raise ValueError("هذا الدفع فشل ولا يمكن تأكيده")

    invoice = lock_invoice_and_installments(db, payment.school_id, payment.invoice_id)
    if invoice is None:
        raise ValueError("الفاتورة غير موجودة")
    if invoice.voided_at is not None or invoice.status == "voided":
        raise ValueError("لا يمكن الدفع لفاتورة ملغاة")

    amount = money(Decimal(str(payment.amount)))
    total = invoice_total(invoice)
    remaining = money(total - invoice_paid_total(invoice))
    if amount > remaining:
        # في حالة سباق/تغير: نقيّد بالمبلغ المتبقي
        amount = remaining
    if amount <= 0:
        payment.status = "failed"
        db.flush()
        return payment

    if not invoice.installments:
        db.add(
            Installment(
                school_id=payment.school_id,
                invoice_id=invoice.id,
                seq=1,
                due_date=invoice.due_date,
                amount=total,
                paid_amount=Decimal("0"),
            )
        )
        db.flush()
        db.refresh(invoice)
    installments = sorted(invoice.installments, key=lambda item: (item.due_date, item.seq))
    to_allocate = amount
    for item in installments:
        if to_allocate <= 0:
            break
        gap = money(Decimal(str(item.amount)) - Decimal(str(item.paid_amount)))
        if gap <= 0:
            continue
        applied = money(min(gap, to_allocate))
        item.paid_amount = money(Decimal(str(item.paid_amount)) + applied)
        to_allocate = money(to_allocate - applied)

    _apply_status(invoice)

    entry = JournalEntry(
        school_id=payment.school_id,
        number=next_journal_number(db, payment.school_id),
        entry_date=school_today(db, payment.school_id),
        kind="payment",
        memo=f"دفع إلكتروني فاتورة {invoice.number} ({payment.provider_ref})",
        invoice_id=invoice.id,
        lines=[
            JournalLine(account_code="1000", account_name="صندوق البنك", debit=amount, credit=Decimal("0")),
            JournalLine(account_code="1100", account_name="ذمة العملاء", debit=Decimal("0"), credit=amount),
        ],
    )
    db.add(entry)
    db.flush()
    _assert_balanced(entry)

    payment.status = "completed"
    payment.completed_at = datetime.now(timezone.utc)
    record_audit(
        db,
        school_id=payment.school_id,
        user_id=actor_user_id,
        action="complete",
        entity="payment",
        entity_id=str(payment.id),
        after={"invoice_id": invoice.id, "amount": str(amount), "status": "completed"},
    )
    return payment


def online_payment_enabled() -> bool:
    """Online checkout is on only for the development mock provider.

    Production rejects the mock provider at startup, so online payment stays
    off there until a real payment provider is integrated.
    """
    settings = get_settings()
    environment = (settings.environment or "").strip().lower()
    provider = (settings.payment_provider or "mock").strip().lower() or "mock"
    return provider == "mock" and environment != "production"


def verify_webhook_secret(provided: Optional[str]) -> bool:
    settings = get_settings()
    secret = (settings.payment_webhook_secret or "").strip()
    if not secret:
        if (settings.environment or "").strip().lower() == "production":
            return False
        # بدون سر مُعدّ: نسمح فقط في وضع mock لتسهيل التطوير.
        return (settings.payment_provider or "mock").strip().lower() == "mock"
    return bool(provided) and hmac.compare_digest(provided or "", secret)
