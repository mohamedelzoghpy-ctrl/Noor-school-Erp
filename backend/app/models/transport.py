from __future__ import annotations

from datetime import time
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.core import TimestampMixin


class Bus(TimestampMixin, Base):
    """حافلة النقل المدرسي."""

    __tablename__ = "buses"
    __table_args__ = (Index("ix_buses_school_id", "school_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    plate_no: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    capacity: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    driver_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    driver_phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )


class BusRoute(TimestampMixin, Base):
    """خط سير حافلة: مجموعة محطات ورسوم نقل اختيارية."""

    __tablename__ = "bus_routes"
    __table_args__ = (
        Index("ix_bus_routes_school_id", "school_id"),
        Index("ix_bus_routes_bus_id", "bus_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    bus_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("buses.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    fee_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    stops: Mapped[list["RouteStop"]] = relationship(
        back_populates="route", cascade="all, delete-orphan", order_by="RouteStop.seq"
    )


class RouteStop(TimestampMixin, Base):
    """محطة داخل خط النقل بترتيبها ووقت الالتقاط."""

    __tablename__ = "route_stops"
    __table_args__ = (Index("ix_route_stops_route_id", "route_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    route_id: Mapped[int] = mapped_column(
        ForeignKey("bus_routes.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    pickup_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)

    route: Mapped[BusRoute] = relationship(back_populates="stops")


class StudentTransport(TimestampMixin, Base):
    """ربط طالب بخط نقل ومحطة في سنة دراسية."""

    __tablename__ = "student_transport"
    __table_args__ = (
        UniqueConstraint("student_id", "academic_year_id", name="uq_student_transport_student_year"),
        Index("ix_student_transport_school_id", "school_id"),
        Index("ix_student_transport_route_id", "route_id"),
        Index(
            "ix_student_transport_school_year_route",
            "school_id",
            "academic_year_id",
            "route_id",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False
    )
    route_id: Mapped[int] = mapped_column(
        ForeignKey("bus_routes.id", ondelete="RESTRICT"), nullable=False
    )
    stop_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("route_stops.id", ondelete="SET NULL"), nullable=True
    )
