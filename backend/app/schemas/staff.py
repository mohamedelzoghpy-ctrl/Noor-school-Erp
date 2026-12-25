from __future__ import annotations

from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class StaffCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    employee_no: Optional[str] = Field(default=None, max_length=30)
    job_title: Optional[str] = Field(default=None, max_length=100)
    phone: Optional[str] = Field(default=None, max_length=30)
    base_salary: Optional[Decimal] = Field(default=None, ge=0, max_digits=12, decimal_places=2)


class StaffUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    employee_no: Optional[str] = Field(default=None, max_length=30)
    job_title: Optional[str] = Field(default=None, max_length=100)
    phone: Optional[str] = Field(default=None, max_length=30)
    base_salary: Optional[Decimal] = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    is_active: Optional[bool] = None


class StaffOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    employee_no: Optional[str] = None
    job_title: Optional[str] = None
    phone: Optional[str] = None
    base_salary: Optional[Decimal] = None
    is_active: bool
