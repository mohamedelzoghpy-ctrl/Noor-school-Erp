from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

ItemCategory = Literal["book", "uniform", "other"]
MovementType = Literal["in", "out"]


class InventoryItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    category: ItemCategory = "book"
    sku: Optional[str] = Field(default=None, max_length=50)
    unit: str = Field(default="قطعة", min_length=1, max_length=30)
    unit_price: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)
    reorder_level: int = Field(default=0, ge=0)


class InventoryItemUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    category: Optional[ItemCategory] = None
    sku: Optional[str] = Field(default=None, max_length=50)
    unit: Optional[str] = Field(default=None, min_length=1, max_length=30)
    unit_price: Optional[Decimal] = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    reorder_level: Optional[int] = Field(default=None, ge=0)
    is_active: Optional[bool] = None


class InventoryItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    category: str
    sku: Optional[str] = None
    unit: str
    unit_price: Decimal
    stock_qty: int
    reorder_level: int
    is_active: bool


class MovementCreate(BaseModel):
    item_id: int
    movement_type: MovementType
    quantity: int = Field(ge=1, le=100000)
    unit_price: Optional[Decimal] = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    reason: Optional[str] = None
    reference: Optional[str] = Field(default=None, max_length=100)
    student_id: Optional[int] = None


class MovementOut(BaseModel):
    id: int
    item_id: int
    item_name: str
    movement_type: str
    quantity: int
    unit_price: Decimal
    reason: Optional[str] = None
    reference: Optional[str] = None
    student_id: Optional[int] = None
    student_no: Optional[str] = None
    stock_qty: int
    created_at: Optional[datetime] = None
