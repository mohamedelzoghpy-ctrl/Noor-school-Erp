from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_db
from app.models import Payment
from app.services.payments import confirm_payment, verify_webhook_secret

router = APIRouter(prefix="/payments", tags=["payments"])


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
    payment = db.scalar(select(Payment).where(Payment.provider_ref == provider_ref))
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الدفع غير موجود")
    try:
        confirm_payment(db, payment=payment, actor_user_id=None)
        db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    return {"status": payment.status, "payment_id": payment.id}
