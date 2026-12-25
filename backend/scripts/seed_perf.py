#!/usr/bin/env python3
"""Seed a synthetic school sized for performance testing (default 50k students).

Run inside the API container (working directory is /app):

    python scripts/seed_perf.py --students 50000 --invoices 5000

The script is additive and refuses to overwrite an existing school with the same
``--school-code``. It creates:
  - school + admin user (credentials printed at the end)
  - academic year, one term, 6 grade levels, 12 sections
  - N students + enrollments (bulk executemany inserts)
  - fee items + M invoices (with invoice lines and one installment each)
  - M term results for a couple of subjects
  - attendance for the last few days for a subset of students
"""
from __future__ import annotations

# ruff: noqa: E402
import argparse
import random
import sys
import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Iterable, Iterator, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import insert, select  # noqa: E402

from app.db.session import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    AcademicYear,
    AttendanceRecord,
    Enrollment,
    FeeItem,
    GradeLevel,
    Installment,
    Invoice,
    InvoiceLine,
    School,
    Section,
    Student,
    Subject,
    Term,
    TermResult,
)
from app.services.setup import create_school_with_admin  # noqa: E402

random.seed(42)


def _chunks(items: List[int], size: int) -> Iterator[List[int]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _batches(rows: Iterable[dict], size: int) -> Iterator[List[dict]]:
    batch: List[dict] = []
    for row in rows:
        batch.append(row)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def seed(args: argparse.Namespace) -> None:
    started = time.perf_counter()
    with SessionLocal() as db:
        existing = db.scalar(select(School.id).where(School.code == args.school_code))
        if existing:
            raise SystemExit(
                f"School {args.school_code!r} already exists (id={existing}); "
                "choose another --school-code or remove it first."
            )
        school, admin = create_school_with_admin(
            db,
            school_name=args.school_name,
            school_code=args.school_code,
            admin_username=args.username,
            admin_password=args.password,
            admin_full_name="مدير بيانات الأداء",
        )
        db.commit()
        school_id = school.id
        admin_id = admin.id

        today = date.today()
        year = AcademicYear(
            school_id=school_id,
            name="2030-2031",
            start_date=date(2030, 9, 1),
            end_date=date(2031, 6, 30),
            is_active=True,
        )
        db.add(year)
        db.flush()
        term = Term(
            school_id=school_id,
            academic_year_id=year.id,
            name="الفصل الأول",
            seq=1,
            start_date=date(2030, 9, 1),
            end_date=date(2030, 12, 31),
            weight=Decimal("100"),
        )
        db.add(term)
        db.flush()
        levels = [GradeLevel(school_id=school_id, name=f"الصف {i}", seq=i) for i in range(1, 7)]
        db.add_all(levels)
        db.flush()
        sections = []
        for level in levels:
            for suffix in ("أ", "ب"):
                sections.append(
                    Section(
                        school_id=school_id,
                        academic_year_id=year.id,
                        grade_level_id=level.id,
                        name=f"{level.name}-{suffix}",
                        capacity=40,
                    )
                )
        db.add_all(sections)
        db.commit()
        section_ids = [section.id for section in sections]

        # ---------------- students ----------------
        student_ids: List[int] = []
        for start in range(0, args.students, 1000):
            count = min(1000, args.students - start)
            rows = [
                {
                    "school_id": school_id,
                    "student_no": f"P{start + offset:06d}",
                    "full_name": f"طالب أداء {start + offset}",
                    "gender": "male" if (start + offset) % 2 == 0 else "female",
                    "status": "active" if (start + offset) % 25 else "inactive",
                    "admission_date": date(2030, 9, 1),
                }
                for offset in range(count)
            ]
            ids = list(
                db.execute(insert(Student).values(rows).returning(Student.id)).scalars().all()
            )
            student_ids.extend(ids)
            db.commit()
            if (start // 1000) % 10 == 0:
                print(f"  students: {len(student_ids)}/{args.students}", flush=True)
        print(f"students seeded: {len(student_ids)} ({time.perf_counter() - started:.1f}s)", flush=True)

        # ---------------- enrollments ----------------
        section_of: dict[int, int] = {}
        enrollment_of: dict[int, int] = {}
        enrollment_rows: list[dict] = []
        for index, student_id in enumerate(student_ids):
            section_id = section_ids[index % len(section_ids)]
            section_of[student_id] = section_id
            enrollment_rows.append(
                {
                    "school_id": school_id,
                    "student_id": student_id,
                    "academic_year_id": year.id,
                    "section_id": section_id,
                    "roll_no": str(index % 100 + 1),
                    "status": "active",
                }
            )
        for batch in _batches(enrollment_rows, 1000):
            results = db.execute(
                insert(Enrollment).values(batch).returning(Enrollment.id, Enrollment.student_id)
            ).all()
            for enrollment_id, student_id in results:
                enrollment_of[student_id] = enrollment_id
            db.commit()
        print(f"enrollments seeded: {len(enrollment_of)}", flush=True)

        # ---------------- subjects + term results ----------------
        subjects = [
            Subject(school_id=school_id, name="اللغة العربية", code="AR"),
            Subject(school_id=school_id, name="الرياضيات", code="MATH"),
        ]
        db.add_all(subjects)
        db.flush()
        subject_ids = [subject.id for subject in subjects]
        result_students = min(args.results, len(student_ids))
        result_rows = []
        for student_id in student_ids[:result_students]:
            for subject_id in subject_ids:
                result_rows.append(
                    {
                        "school_id": school_id,
                        "academic_year_id": year.id,
                        "term_id": term.id,
                        "student_id": student_id,
                        "subject_id": subject_id,
                        "weighted_score": Decimal("85.00"),
                        "letter": "A",
                        "is_pass": True,
                        "calculations": {"assessed": 2},
                    }
                )
        for batch in _batches(result_rows, 1000):
            db.execute(insert(TermResult), batch)
            db.commit()
        print(f"term results seeded: {len(result_rows)}", flush=True)

        # ---------------- fee items + invoices ----------------
        tuition = FeeItem(
            school_id=school_id,
            academic_year_id=year.id,
            name="الرسوم الدراسية",
            amount=Decimal("1000.00"),
        )
        bus = FeeItem(
            school_id=school_id,
            academic_year_id=year.id,
            name="النقل المدرسي",
            amount=Decimal("300.00"),
        )
        db.add_all([tuition, bus])
        db.commit()
        invoice_count = min(args.invoices, len(student_ids))
        issue_date = date(2030, 9, 5)
        due_date = date(2030, 10, 5)
        created = 0
        for batch_index, student_batch in enumerate(_chunks(student_ids[:invoice_count], 500), start=1):
            invoice_rows = []
            for offset, student_id in enumerate(student_batch):
                seq = created + offset + 1
                invoice_rows.append(
                    {
                        "school_id": school_id,
                        "student_id": student_id,
                        "enrollment_id": enrollment_of[student_id],
                        "academic_year_id": year.id,
                        "term_id": term.id,
                        "number": f"INV-{year.id}-{term.id}-{seq:04d}",
                        "issue_date": issue_date,
                        "due_date": due_date,
                        "status": "issued",
                    }
                )
            invoice_ids = list(
                db.execute(insert(Invoice).values(invoice_rows).returning(Invoice.id)).scalars().all()
            )
            line_rows = []
            installment_rows = []
            for invoice_id in invoice_ids:
                line_rows.append(
                    {
                        "invoice_id": invoice_id,
                        "fee_item_id": tuition.id,
                        "description": tuition.name,
                        "quantity": 1,
                        "unit_price": tuition.amount,
                    }
                )
                line_rows.append(
                    {
                        "invoice_id": invoice_id,
                        "fee_item_id": bus.id,
                        "description": bus.name,
                        "quantity": 1,
                        "unit_price": bus.amount,
                    }
                )
                installment_rows.append(
                    {
                        "school_id": school_id,
                        "invoice_id": invoice_id,
                        "seq": 1,
                        "due_date": due_date,
                        "amount": Decimal("1300.00"),
                        "paid_amount": Decimal("0.00"),
                    }
                )
            db.execute(insert(InvoiceLine), line_rows)
            db.execute(insert(Installment), installment_rows)
            db.commit()
            created += len(invoice_ids)
            if batch_index % 10 == 0:
                print(f"  invoices: {created}/{invoice_count}", flush=True)
        print(f"invoices seeded: {created} ({time.perf_counter() - started:.1f}s)", flush=True)

        # ---------------- attendance ----------------
        attendance_students = student_ids[: min(args.attendance_students, len(student_ids))]
        attendance_days = args.attendance_days
        attendance_rows = 0
        for day_offset in range(1, attendance_days + 1):
            day = today - timedelta(days=day_offset)
            rows = []
            for index, student_id in enumerate(attendance_students):
                status = "absent" if (index + day_offset) % 17 == 0 else (
                    "late" if (index + day_offset) % 23 == 0 else "present"
                )
                rows.append(
                    {
                        "school_id": school_id,
                        "academic_year_id": year.id,
                        "section_id": section_of[student_id],
                        "student_id": student_id,
                        "attendance_date": day,
                        "period_no": 0,
                        "status": status,
                        "recorded_by": admin_id,
                    }
                )
            for batch in _batches(rows, 1000):
                db.execute(insert(AttendanceRecord), batch)
            db.commit()
            attendance_rows += len(rows)
        print(f"attendance rows seeded: {attendance_rows}", flush=True)

    elapsed = time.perf_counter() - started
    print("\nSeed complete in %.1fs" % elapsed)
    print(f"  school_code : {args.school_code}")
    print(f"  username    : {args.username}")
    print(f"  password    : {args.password}")
    print(f"  students    : {args.students}")
    print(f"  invoices    : {invoice_count}")
    print(f"  year_id     : {year.id} (active), term_id: {term.id}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--students", type=int, default=50000, help="number of students to create (default 50000)")
    parser.add_argument("--invoices", type=int, default=5000, help="number of invoices to create (default 5000)")
    parser.add_argument("--results", type=int, default=2000, help="students with term results (default 2000)")
    parser.add_argument("--attendance-students", type=int, default=5000, help="students with attendance rows")
    parser.add_argument("--attendance-days", type=int, default=5, help="days of attendance to seed")
    parser.add_argument("--school-code", default="PERF")
    parser.add_argument("--school-name", default="مدرسة اختبار الأداء")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="Admin@12345")
    args = parser.parse_args()
    if args.students < 1:
        raise SystemExit("--students must be >= 1")
    seed(args)


if __name__ == "__main__":
    main()
