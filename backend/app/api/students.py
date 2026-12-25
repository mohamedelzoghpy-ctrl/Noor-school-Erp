from __future__ import annotations

import csv
import io
import uuid
from datetime import date, datetime, timezone
from typing import Iterator, Optional

try:
    import openpyxl
except Exception:  # pragma: no cover
    openpyxl = None

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import require_permissions
from app.core.security import hash_password
from app.db.session import get_db
from app.models import (
    AcademicYear,
    Enrollment,
    Guardian,
    Role,
    Section,
    Student,
    StudentGuardian,
    User,
)
from app.schemas.common import Message, Page
from app.schemas.students import (
    EnrollmentCreate,
    EnrollmentOut,
    GuardianCreate,
    GuardianLinkOut,
    GuardianOut,
    GuardianPortalAccountCreate,
    GuardianPortalAccountOut,
    LinkGuardianRequest,
    StudentCreate,
    StudentDetail,
    StudentOut,
    StudentUpdate,
)
from app.services.audit import record_audit, snapshot

router = APIRouter(tags=["students"])

view = require_permissions("students.view")
manage = require_permissions("students.manage")

STUDENT_FIELDS = ["student_no", "full_name", "birth_date", "gender", "national_id", "status", "admission_date", "notes"]


def _parse_date(value: Optional[str]):
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _get_student(db: Session, school_id: int, student_id: int) -> Student:
    student = db.get(Student, student_id)
    if student is None or student.school_id != school_id or student.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الطالب غير موجود")
    return student


def _commit(db: Session, conflict_detail: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=conflict_detail
        ) from exc


# ================================================================ الطلاب
@router.get("/students", response_model=Page[StudentOut])
def list_students(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(default=None),
    student_status: Optional[str] = Query(default=None, alias="status"),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> Page[StudentOut]:
    query = select(Student).where(
        Student.school_id == user.school_id, Student.deleted_at.is_(None)
    )
    if search:
        like = f"%{search}%"
        query = query.where(
            or_(
                Student.full_name.ilike(like),
                Student.student_no.ilike(like),
                Student.national_id.ilike(like),
            )
        )
    if student_status:
        query = query.where(Student.status == student_status)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Student.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return Page(
        items=[StudentOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/students", response_model=StudentOut, status_code=status.HTTP_201_CREATED)
def create_student(
    payload: StudentCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Student:
    data = payload.model_dump()
    student_no = (data.pop("student_no") or "").strip() or None

    if student_no:
        duplicate = db.scalar(
            select(Student.id).where(
                Student.school_id == user.school_id, Student.student_no == student_no
            )
        )
        if duplicate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="رقم الطالب مستخدم بالفعل"
            )

    student = Student(school_id=user.school_id, student_no=student_no or "pending", **data)
    db.add(student)
    db.flush()
    if not student_no:
        student.student_no = f"{student.id:06d}"

    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="student",
        entity_id=str(student.id),
        after=snapshot(student, STUDENT_FIELDS),
    )
    _commit(db, "رقم الطالب مستخدم بالفعل")
    db.refresh(student)
    return student


@router.get("/students/import-template", response_model=None)
def download_import_template(user: User = Depends(manage)):
    """تنزيل نموذج Excel لاستيراد الطلاب."""
    if openpyxl is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="مكتبة Excel غير متاحة")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "students"
    headers = ["student_no", "full_name", "birth_date", "gender", "national_id", "status", "admission_date", "notes"]
    ws.append(headers)
    ws.append(["S001", "أحمد محمد", "2010-05-01", "male", "1234567890", "active", "2026-09-01", "ملاحظة"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=students_import_template.xlsx"},
    )

@router.get("/students/{student_id}", response_model=StudentDetail)
def get_student(
    student_id: int,
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> StudentDetail:
    student = _get_student(db, user.school_id, student_id)
    detail = StudentDetail.model_validate(student)

    links = db.execute(
        select(StudentGuardian, Guardian)
        .join(Guardian, Guardian.id == StudentGuardian.guardian_id)
        .where(StudentGuardian.student_id == student.id)
    ).all()
    detail.guardians = [
        GuardianLinkOut(
            guardian_id=guardian.id,
            full_name=guardian.full_name,
            phone=guardian.phone,
            relation=link.relation,
            is_primary=link.is_primary,
        )
        for link, guardian in links
    ]

    enrollments = db.scalars(
        select(Enrollment).where(Enrollment.student_id == student.id).order_by(Enrollment.id.desc())
    ).all()
    detail.enrollments = [EnrollmentOut.model_validate(item) for item in enrollments]
    return detail


@router.patch("/students/{student_id}", response_model=StudentOut)
def update_student(
    student_id: int,
    payload: StudentUpdate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Student:
    student = _get_student(db, user.school_id, student_id)
    data = payload.model_dump(exclude_unset=True)

    if "student_no" in data and data["student_no"] != student.student_no:
        duplicate = db.scalar(
            select(Student.id).where(
                Student.school_id == user.school_id,
                Student.student_no == data["student_no"],
                Student.id != student.id,
            )
        )
        if duplicate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="رقم الطالب مستخدم بالفعل"
            )

    before = snapshot(student, STUDENT_FIELDS)
    for field, value in data.items():
        setattr(student, field, value)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update",
        entity="student",
        entity_id=str(student.id),
        before=before,
        after=snapshot(student, STUDENT_FIELDS),
    )
    _commit(db, "رقم الطالب مستخدم بالفعل")
    db.refresh(student)
    return student


@router.delete("/students/{student_id}", response_model=Message)
def delete_student(
    student_id: int,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Message:
    student = _get_student(db, user.school_id, student_id)
    before = snapshot(student, ["student_no", "full_name"])
    student.deleted_at = datetime.now(timezone.utc)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="student",
        entity_id=str(student.id),
        before=before,
    )
    db.commit()
    return Message(detail="تم حذف الطالب")


# ================================================================ أولياء الأمور
@router.get("/guardians", response_model=Page[GuardianOut])
def list_guardians(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(default=None),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> Page[GuardianOut]:
    query = select(Guardian).where(Guardian.school_id == user.school_id)
    if search:
        like = f"%{search}%"
        query = query.where(
            or_(
                Guardian.full_name.ilike(like),
                Guardian.phone.ilike(like),
                Guardian.national_id.ilike(like),
            )
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Guardian.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return Page(
        items=[GuardianOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/guardians", response_model=GuardianOut, status_code=status.HTTP_201_CREATED)
def create_guardian(
    payload: GuardianCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Guardian:
    guardian = Guardian(
        school_id=user.school_id,
        full_name=payload.full_name,
        phone=payload.phone,
        email=payload.email,
        national_id=payload.national_id,
        address=payload.address,
        occupation=payload.occupation,
    )
    db.add(guardian)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="guardian",
        entity_id=str(guardian.id),
        after=snapshot(guardian, ["full_name", "phone", "email"]),
    )
    db.commit()
    db.refresh(guardian)
    return guardian


@router.post(
    "/guardians/{guardian_id}/portal-account",
    response_model=GuardianPortalAccountOut,
    status_code=status.HTTP_201_CREATED,
)
def create_guardian_portal_account(
    guardian_id: int,
    payload: GuardianPortalAccountCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> GuardianPortalAccountOut:
    """ينشئ حساب بوابة لولي أمر ويربطه به، ليرى أبناءه ودرجاتهم وفواتيرهم."""
    guardian = db.get(Guardian, guardian_id)
    if guardian is None or guardian.school_id != user.school_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="ولي الأمر غير موجود"
        )
    if guardian.user_id is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="لولي الأمر حساب بوابة بالفعل"
        )
    duplicate = db.scalar(
        select(User.id).where(
            User.school_id == user.school_id,
            func.lower(User.username) == payload.username.strip().lower(),
        )
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="اسم المستخدم مستخدم بالفعل"
        )
    role = db.scalar(
        select(Role).where(Role.school_id == user.school_id, Role.code == "guardian")
    )
    account = User(
        school_id=user.school_id,
        role_id=role.id if role else None,
        username=payload.username,
        full_name=payload.full_name or guardian.full_name,
        email=payload.email or guardian.email,
        phone=payload.phone or guardian.phone,
        password_hash=hash_password(payload.password),
        is_active=True,
        must_change_password=True,
        linked_type="guardian",
        linked_id=guardian.id,
    )
    db.add(account)
    db.flush()
    guardian.user_id = account.id
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create_portal_account",
        entity="guardian",
        entity_id=str(guardian.id),
        after={"user_id": account.id, "username": account.username},
    )
    _commit(db, "اسم المستخدم مستخدم بالفعل")
    db.refresh(account)
    return GuardianPortalAccountOut(
        user_id=account.id, guardian_id=guardian.id, username=account.username
    )


@router.post(
    "/students/{student_id}/guardians",
    response_model=GuardianLinkOut,
    status_code=status.HTTP_201_CREATED,
)
def link_guardian(
    student_id: int,
    payload: LinkGuardianRequest,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> GuardianLinkOut:
    student = _get_student(db, user.school_id, student_id)

    if payload.guardian_id is not None:
        guardian = db.get(Guardian, payload.guardian_id)
        if guardian is None or guardian.school_id != user.school_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="ولي الأمر غير موجود"
            )
    else:
        if not payload.full_name or len(payload.full_name.strip()) < 2:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="اسم ولي الأمر مطلوب",
            )
        guardian = Guardian(
            school_id=user.school_id,
            full_name=payload.full_name.strip(),
            phone=payload.phone,
            email=payload.email,
        )
        db.add(guardian)
        db.flush()

    existing = db.get(
        StudentGuardian, {"student_id": student.id, "guardian_id": guardian.id}
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="ولي الأمر مرتبط بالطالب بالفعل"
        )

    if payload.is_primary:
        db.execute(
            update(StudentGuardian)
            .where(StudentGuardian.student_id == student.id)
            .values(is_primary=False)
        )

    db.add(
        StudentGuardian(
            student_id=student.id,
            guardian_id=guardian.id,
            relation=payload.relation,
            is_primary=payload.is_primary,
        )
    )
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="link_guardian",
        entity="student",
        entity_id=str(student.id),
        after={"guardian_id": guardian.id, "relation": payload.relation, "is_primary": payload.is_primary},
    )
    db.commit()
    return GuardianLinkOut(
        guardian_id=guardian.id,
        full_name=guardian.full_name,
        phone=guardian.phone,
        relation=payload.relation,
        is_primary=payload.is_primary,
    )


@router.delete("/students/{student_id}/guardians/{guardian_id}", response_model=Message)
def unlink_guardian(
    student_id: int,
    guardian_id: int,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Message:
    student = _get_student(db, user.school_id, student_id)
    link = db.get(StudentGuardian, {"student_id": student.id, "guardian_id": guardian_id})
    if link is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="الرابط غير موجود"
        )
    db.delete(link)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="unlink_guardian",
        entity="student",
        entity_id=str(student.id),
        before={"guardian_id": guardian_id},
    )
    db.commit()
    return Message(detail="تم فصل ولي الأمر عن الطالب")


# ================================================================ التسجيل
@router.post("/enrollments", response_model=EnrollmentOut, status_code=status.HTTP_201_CREATED)
def create_enrollment(
    payload: EnrollmentCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Enrollment:
    student = _get_student(db, user.school_id, payload.student_id)

    year = db.get(AcademicYear, payload.academic_year_id)
    if year is None or year.school_id != user.school_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="السنة الدراسية غير موجودة"
        )

    if payload.section_id is not None:
        section = db.get(Section, payload.section_id)
        if section is None or section.school_id != user.school_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="القسم غير موجود"
            )
        if section.academic_year_id != year.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="القسم لا يتبع هذه السنة الدراسية",
            )

    duplicate = db.scalar(
        select(Enrollment.id).where(
            Enrollment.student_id == student.id,
            Enrollment.academic_year_id == year.id,
        )
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="الطالب مسجل بالفعل في هذه السنة الدراسية",
        )

    enrollment = Enrollment(
        school_id=user.school_id,
        student_id=student.id,
        academic_year_id=year.id,
        section_id=payload.section_id,
        roll_no=payload.roll_no,
        status="active",
    )
    db.add(enrollment)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="enroll",
        entity="student",
        entity_id=str(student.id),
        after={
            "academic_year_id": year.id,
            "section_id": payload.section_id,
            "roll_no": payload.roll_no,
        },
    )
    _commit(db, "الطالب مسجل بالفعل في هذه السنة الدراسية")
    db.refresh(enrollment)
    return enrollment


# ================================================================ استيراد جماعي (CSV)
IMPORT_BATCH_SIZE = 500


def _iter_import_rows(filename: str, raw: bytes) -> Iterator[dict]:
    """يبث صفوف ملف الاستيراد (CSV أو XLSX) دون تحميلها كلها في الذاكرة."""
    if filename.endswith(".csv"):
        try:
            content = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="تعذر قراءة ملف CSV؛ تأكد من ترميز UTF-8",
            ) from exc
        reader = csv.DictReader(io.StringIO(content))
        if not reader.fieldnames:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="الملف فارغ أو بلا صف عناوين",
            )
        yield from reader
        return

    if openpyxl is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="مكتبة Excel غير متاحة")
    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - ملف تالف/ليس xlsx
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="تعذر قراءة ملف Excel",
        ) from exc
    try:
        ws = wb.active
        if ws is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="الملف لا يحتوي أوراقًا"
            )
        header_row = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), None)
        if header_row is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="الملف فارغ أو بلا صف عناوين"
            )
        header = [
            str(value).strip() if value is not None else "" for value in header_row
        ]
        for row in ws.iter_rows(min_row=2, values_only=True):
            if all(value is None or str(value).strip() == "" for value in row):
                continue
            yield {header[i]: (row[i] if i < len(row) else None) for i in range(len(header))}
    finally:
        wb.close()


def _normalize_import_row(row: Optional[dict]) -> dict:
    return {
        k: ("" if v is None else (v.strftime("%Y-%m-%d") if hasattr(v, "strftime") else str(v)))
        for k, v in (row or {}).items()
    }


@router.post("/students/import", status_code=status.HTTP_200_OK)
async def import_students_csv(
    file: UploadFile = File(...),
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> dict:
    """استيراد طلاب من ملف CSV أو XLSX.

    الأعمدة: student_no,full_name,birth_date,gender,national_id,status,admission_date,notes

    - صيغة .xls القديمة مرفوضة (استخدم .xlsx أو .csv).
    - الحد الأقصى للحجم `IMPORT_MAX_BYTES` (5MB افتراضيًا) وعدد الصفوف
      `IMPORT_MAX_ROWS` (5000 افتراضيًا).
    - تُعالج الصفوف على دفعات (500) باستعلامات وجود مسبقة لكل دفعة،
      ويُسجَّل الاستيراد في سجل التدقيق.
    """
    settings = get_settings()
    filename = (file.filename or "").strip().lower()
    if filename.endswith(".xls") and not filename.endswith(".xlsx"):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="صيغة .xls غير مدعومة؛ احفظ الملف بصيغة .xlsx أو .csv",
        )
    if not filename.endswith((".csv", ".xlsx")):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="صيغة الملف غير مدعومة؛ المسموح .csv أو .xlsx فقط",
        )

    max_bytes = settings.import_max_bytes
    raw = await file.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"حجم الملف يتجاوز الحد الأقصى ({max_bytes} بايت)",
        )

    max_rows = settings.import_max_rows
    created = 0
    skipped = 0
    processed = 0
    errors: list[dict] = []

    def flush_batch(batch: list[tuple[int, Student, bool]]) -> None:
        nonlocal created, skipped
        if not batch:
            return
        numbers = [student.student_no for _, student, generated in batch if not generated]
        existing: set[str] = set()
        if numbers:
            for start in range(0, len(numbers), 500):
                chunk = numbers[start : start + 500]
                existing.update(
                    db.scalars(
                        select(Student.student_no).where(
                            Student.school_id == user.school_id,
                            Student.student_no.in_(chunk),
                        )
                    ).all()
                )
        seen_in_batch: set[str] = set()
        pending: list[tuple[Student, bool]] = []
        for _idx, student, generated in batch:
            if not generated:
                if student.student_no in existing or student.student_no in seen_in_batch:
                    skipped += 1
                    continue
                seen_in_batch.add(student.student_no)
            db.add(student)
            pending.append((student, generated))
        if not pending:
            return
        db.flush()
        for student, generated in pending:
            if generated:
                student.student_no = f"{student.id:06d}"
        created += len(pending)

    batch: list[tuple[int, Student, bool]] = []
    try:
        for idx, raw_row in enumerate(_iter_import_rows(filename, raw), start=2):
            processed += 1
            if processed > max_rows:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"عدد الصفوف يتجاوز الحد الأقصى ({max_rows})",
                )
            row = _normalize_import_row(raw_row)
            full_name = (row.get("full_name") or "").strip()
            if not full_name:
                errors.append({"row": idx, "error": "اسم الطالب مطلوب"})
                continue
            student_no = (row.get("student_no") or "").strip() or None
            generated = student_no is None
            student = Student(
                school_id=user.school_id,
                # Temporary unique placeholder until the id-based number is assigned.
                student_no=student_no or f"__pending_{uuid.uuid4().hex}",
                full_name=full_name,
                birth_date=_parse_date(row.get("birth_date")),
                gender=(row.get("gender") or "").strip() or None,
                national_id=(row.get("national_id") or "").strip() or None,
                status=(row.get("status") or "active").strip() or "active",
                admission_date=_parse_date(row.get("admission_date")),
                notes=(row.get("notes") or "").strip() or None,
            )
            batch.append((idx, student, generated))
            if len(batch) >= IMPORT_BATCH_SIZE:
                flush_batch(batch)
                batch = []
        flush_batch(batch)
        record_audit(
            db,
            school_id=user.school_id,
            user_id=user.id,
            action="import",
            entity="student",
            after={
                "filename": file.filename,
                "rows": processed,
                "created": created,
                "skipped": skipped,
                "errors": len(errors),
            },
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="فشل استيراد الملف؛ تحقق من البيانات",
        ) from exc

    return {"created": created, "skipped": skipped, "errors": errors}
