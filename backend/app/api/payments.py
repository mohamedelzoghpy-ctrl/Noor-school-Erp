from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_db
from app.models import Payment
from app.services.payments import confirm_payment, verify_webhook_secret

router = APIRouter(prefix="/payments", tags=["payments"])

# Only an explicit success event from the payment's own provider can complete a payment.
SUCCESS_EVENTS = {"payment.succeeded", "payment.completed", "payment.paid", "charge.succeeded"}
SUCCESS_STATUSES = {"succeeded", "completed", "paid"}


def _normalize(value: object) -> str:
    return str(value or "").strip().lower()


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@router.post("/webhook")
def payment_webhook(
    payload: dict,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    db: Session = Depends(get_db),
) -> dict:
    if not verify_webhook_secret(x_webhook_secret):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="سر التحقق غير صالح")
    provider_ref = payload.get("provider_ref") or payload.get("reference")
    if not provider_ref:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="معرّف الدفع مطلوب")
    payment = db.scalar(select(Payment).where(Payment.provider_ref == str(provider_ref)))
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الدفع غير موجود")

    event = _normalize(payload.get("event") or payload.get("type"))
    event_status = _normalize(payload.get("status"))
    if event not in SUCCESS_EVENTS and event_status not in SUCCESS_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="نوع حدث الدفع غير مدعوم"
        )

    provider = _normalize(payload.get("provider"))
    if provider and provider != _normalize(payment.provider):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="مزود الدفع غير مطابق"
        )

    raw_amount = payload.get("amount")
    if raw_amount is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="مبلغ الدفع مطلوب")
    try:
        amount = _money(Decimal(str(raw_amount)))
    except (InvalidOperation, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="مبلغ الدفع غير صالح"
        ) from exc
    if amount != _money(Decimal(str(payment.amount))):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="مبلغ الدفع لا يطابق العملية"
        )

    if _normalize(payload.get("currency")) != _normalize(payment.currency):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="عملة الدفع لا تطابق العملية"
        )

    try:
        confirm_payment(db, payment=payment, actor_user_id=None)
        db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    return {"status": payment.status, "payment_id": payment.id}
