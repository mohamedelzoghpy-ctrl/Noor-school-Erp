from __future__ import annotations

from datetime import datetime, time
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class BusCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    plate_no: Optional[str] = Field(default=None, max_length=30)
    capacity: Optional[int] = Field(default=None, ge=1, le=200)
    driver_name: Optional[str] = Field(default=None, max_length=150)
    driver_phone: Optional[str] = Field(default=None, max_length=30)


class BusUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    plate_no: Optional[str] = Field(default=None, max_length=30)
    capacity: Optional[int] = Field(default=None, ge=1, le=200)
    driver_name: Optional[str] = Field(default=None, max_length=150)
    driver_phone: Optional[str] = Field(default=None, max_length=30)
    is_active: Optional[bool] = None


class BusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    plate_no: Optional[str] = None
    capacity: Optional[int] = None
    driver_name: Optional[str] = None
    driver_phone: Optional[str] = None
    is_active: bool


class RouteStopOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    route_id: int
    name: str
    seq: int
    pickup_time: Optional[time] = None


class RouteStopCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    seq: int = Field(default=1, ge=1)
    pickup_time: Optional[time] = None


class RouteCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    bus_id: Optional[int] = None
    fee_amount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)


class RouteUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    bus_id: Optional[int] = None
    fee_amount: Optional[Decimal] = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    is_active: Optional[bool] = None


class RouteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    bus_id: Optional[int] = None
    bus_name: Optional[str] = None
    fee_amount: Decimal
    is_active: bool
    stops: List[RouteStopOut] = []


class TransportAssignmentCreate(BaseModel):
    student_id: int
    academic_year_id: int
    route_id: int
    stop_id: Optional[int] = None


class TransportAssignmentOut(BaseModel):
    id: int
    student_id: int
    student_no: str
    full_name: str
    academic_year_id: int
    route_id: int
    route_name: str
    stop_id: Optional[int] = None
    stop_name: Optional[str] = None
    created_at: Optional[datetime] = None
