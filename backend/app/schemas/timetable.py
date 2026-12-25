from __future__ import annotations

from datetime import time
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class PeriodCreate(BaseModel):
    seq: int = Field(ge=1, le=30)
    name: Optional[str] = Field(default=None, max_length=50)
    start_time: Optional[time] = None
    end_time: Optional[time] = None


class PeriodOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    seq: int
    name: Optional[str] = None
    start_time: Optional[time] = None
    end_time: Optional[time] = None


class TimetableSlotIn(BaseModel):
    day_of_week: int = Field(ge=0, le=6)
    period_no: int = Field(ge=1, le=20)
    subject_id: int
    staff_id: Optional[int] = None


class TimetableSaveRequest(BaseModel):
    slots: List[TimetableSlotIn] = Field(default_factory=list, max_length=300)


class TimetableSlotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    section_id: int
    day_of_week: int
    period_no: int
    subject_id: int
    staff_id: Optional[int] = None
