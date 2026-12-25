from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

InvoiceStatus = Literal["issued", "paid", "partially_paid", "voided"]
JournalKind = Literal["payment", "expense", "other", "reversal", "payroll"]


# ---------------------------------------------------------------- بنود الرسوم
class FeeItemCreate(BaseModel):
    academic_year_id: int
    name: str = Field(min_length=2, max_length=150)
    amount: Decimal = Field(gt=0)
    grade_level_id: Optional[int] = None
    section_id: Optional[int] = None
    is_recurring: bool = False
    description: Optional[str] = Field(default=None, max_length=1000)


class FeeItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    academic_year_id: int
    grade_level_id: Optional[int] = None
    section_id: Optional[int] = None
    name: str
    amount: Decimal
    is_recurring: bool
    is_active: bool
    description: Optional[str] = None


# ---------------------------------------------------------------- خطط الرسوم
class FeePlanItemIn(BaseModel):
    fee_item_id: int
    quantity: int = Field(default=1, ge=1, le=1000)


class FeePlanItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    fee_item_id: int
    quantity: int


class FeePlanCreate(BaseModel):
    academic_year_id: int
    name: str = Field(min_length=2, max_length=150)
    grade_level_id: Optional[int] = None
    section_id: Optional[int] = None
    items: List[FeePlanItemIn] = Field(default_factory=list, max_length=200)


class FeePlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    academic_year_id: int
    grade_level_id: Optional[int] = None
    section_id: Optional[int] = None
    name: str
    is_active: bool
    items: List[FeePlanItemOut] = Field(default_factory=list)


# ---------------------------------------------------------------- الفواتير
class InvoiceLineIn(BaseModel):
    description: str = Field(min_length=1, max_length=200)
    quantity: int = Field(default=1, ge=1, le=10000)
    unit_price: Decimal = Field(ge=0)
    fee_item_id: Optional[int] = None


class InvoiceLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    fee_item_id: Optional[int] = None
    description: str
    quantity: int
    unit_price: Decimal
    total: Decimal


class InstallmentIn(BaseModel):
    due_date: date
    amount: Decimal = Field(gt=0)


class InstallmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_id: int
    seq: int
    due_date: date
    amount: Decimal
    paid_amount: Decimal
    remaining: Decimal


class InvoiceCreate(BaseModel):
    student_id: int
    enrollment_id: int
    academic_year_id: int
    term_id: int
    issue_date: date
    due_date: date
    lines: List[InvoiceLineIn] = Field(min_length=1, max_length=200)
    installments: List[InstallmentIn] = Field(default_factory=list, max_length=100)
    notes: Optional[str] = Field(default=None, max_length=1000)


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    student_id: int
    enrollment_id: int
    academic_year_id: int
    term_id: int
    issue_date: date
    due_date: date
    status: InvoiceStatus
    notes: Optional[str] = None
    total: Decimal
    paid_total: Decimal
    voided_at: Optional[datetime] = None
    voided_reason: Optional[str] = None
    lines: List[InvoiceLineOut] = Field(default_factory=list)
    installments: List[InstallmentOut] = Field(default_factory=list)


class InvoiceSummaryRow(BaseModel):
    id: int
    number: str
    student_id: int
    student_no: str
    full_name: str
    academic_year_id: int
    term_id: int
    status: InvoiceStatus
    total: Decimal
    paid_total: Decimal
    due_date: date
    voided_at: Optional[datetime] = None
    voided_reason: Optional[str] = None


class VoidInvoiceRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=255)


class VoidInvoiceResponse(BaseModel):
    invoice: InvoiceOut
    reversed_entry_ids: List[int] = Field(default_factory=list)


# ---------------------------------------------------------------- القيود المحاسبية
class JournalLineIn(BaseModel):
    account_code: str = Field(min_length=1, max_length=30)
    account_name: str = Field(min_length=1, max_length=150)
    debit: Decimal = Field(default=Decimal("0"), ge=0)
    credit: Decimal = Field(default=Decimal("0"), ge=0)


class JournalLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_code: str
    account_name: str
    debit: Decimal
    credit: Decimal


class JournalEntryCreate(BaseModel):
    number: str = Field(min_length=1, max_length=40)
    entry_date: date
    kind: JournalKind = "payment"
    memo: Optional[str] = Field(default=None, max_length=255)
    lines: List[JournalLineIn] = Field(min_length=2, max_length=200)


class ExpenseCreate(BaseModel):
    expense_date: date
    category: str = Field(min_length=2, max_length=60)
    description: str = Field(min_length=2, max_length=255)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    payment_method: Literal["cash", "bank"] = "cash"
    beneficiary: Optional[str] = Field(default=None, max_length=150)
    reference: Optional[str] = Field(default=None, max_length=80)


class ExpenseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    expense_date: date
    category: str
    description: str
    amount: Decimal
    payment_method: str
    beneficiary: Optional[str] = None
    reference: Optional[str] = None
    journal_entry_id: Optional[int] = None
    created_at: Optional[datetime] = None


class TrialBalanceRow(BaseModel):
    account_code: str
    account_name: str
    debit: Decimal
    credit: Decimal
    balance: Decimal


class TrialBalanceOut(BaseModel):
    from_date: Optional[date] = None
    to_date: Optional[date] = None
    rows: List[TrialBalanceRow] = Field(default_factory=list)
    total_debit: Decimal
    total_credit: Decimal


class LedgerRow(BaseModel):
    entry_id: int
    entry_number: str
    entry_date: date
    kind: str
    memo: Optional[str] = None
    debit: Decimal
    credit: Decimal
    balance: Decimal


class LedgerOut(BaseModel):
    account_code: str
    from_date: Optional[date] = None
    to_date: Optional[date] = None
    rows: List[LedgerRow] = Field(default_factory=list)
    total_debit: Decimal
    total_credit: Decimal


class JournalEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    entry_date: date
    kind: JournalKind
    memo: Optional[str] = None
    total_debit: Decimal
    total_credit: Decimal
    invoice_id: Optional[int] = None
    reversal_of_id: Optional[int] = None
    lines: List[JournalLineOut] = Field(default_factory=list)
