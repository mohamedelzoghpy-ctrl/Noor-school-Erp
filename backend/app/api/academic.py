from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import require_any_permission, require_permissions
from app.db.session import get_db
from app.models import AcademicYear, Enrollment, GradeLevel, Section, Subject, Term, User
from app.schemas.academic import (
    AcademicYearCreate,
    AcademicYearOut,
    AcademicYearUpdate,
    GradeLevelCreate,
    GradeLevelOut,
    GradeLevelUpdate,
    SectionCreate,
    SectionOut,
    SectionUpdate,
    SubjectCreate,
    SubjectOut,
    SubjectUpdate,
    TermCreate,
    TermOut,
    TermUpdate,
)
from app.schemas.common import Message
from app.services.audit import record_audit, snapshot

router = APIRouter(tags=["academic"])

view = require_permissions("academic.view")
manage = require_permissions("academic.manage")
# السنة والفصل يُقرآن أيضًا من صفحات الرسوم والمحاسبة.
calendar_view = require_any_permission("academic.view", "fees.view", "accounting.view")


def _get_year(db: Session, school_id: int, year_id: int) -> AcademicYear:
    year = db.get(AcademicYear, year_id)
    if year is None or year.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="السنة الدراسية غير موجودة")
    return year


def _get_term(db: Session, school_id: int, term_id: int) -> Term:
    term = db.get(Term, term_id)
    if term is None or term.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الفصل الدراسي غير موجود")
    return term


def _get_level(db: Session, school_id: int, level_id: int) -> GradeLevel:
    level = db.get(GradeLevel, level_id)
    if level is None or level.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الصف الدراسي غير موجود")
    return level


def _get_section(db: Session, school_id: int, section_id: int) -> Section:
    section = db.get(Section, section_id)
    if section is None or section.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="القسم غير موجود")
    return section


def _get_subject(db: Session, school_id: int, subject_id: int) -> Subject:
    subject = db.get(Subject, subject_id)
    if subject is None or subject.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المادة غير موجودة")
    return subject


def _commit(db: Session, conflict_detail: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=conflict_detail
        ) from exc


# ================================================================ السنوات الدراسية
@router.get("/academic-years", response_model=List[AcademicYearOut])
def list_years(
    user: User = Depends(calendar_view), db: Session = Depends(get_db)
) -> List[AcademicYear]:
    return list(
        db.scalars(
            select(AcademicYear)
            .where(AcademicYear.school_id == user.school_id)
            .order_by(AcademicYear.start_date.desc(), AcademicYear.id.desc())
        ).all()
    )


@router.post("/academic-years", response_model=AcademicYearOut, status_code=status.HTTP_201_CREATED)
def create_year(
    payload: AcademicYearCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> AcademicYear:
    duplicate = db.scalar(
        select(AcademicYear.id).where(
            AcademicYear.school_id == user.school_id,
            AcademicYear.name == payload.name,
        )
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="السنة الدراسية موجودة")

    if payload.is_active:
        db.execute(
            update(AcademicYear)
            .where(AcademicYear.school_id == user.school_id, AcademicYear.is_active.is_(True))
            .values(is_active=False)
        )

    year = AcademicYear(
        school_id=user.school_id,
        name=payload.name,
        start_date=payload.start_date,
        end_date=payload.end_date,
        is_active=payload.is_active,
    )
    db.add(year)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="academic_year",
        entity_id=str(year.id),
        after=snapshot(year, ["name", "start_date", "end_date", "is_active"]),
    )
    _commit(db, "السنة الدراسية موجودة")
    db.refresh(year)
    return year


@router.patch("/academic-years/{year_id}", response_model=AcademicYearOut)
def update_year(
    year_id: int,
    payload: AcademicYearUpdate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> AcademicYear:
    year = _get_year(db, user.school_id, year_id)
    data = payload.model_dump(exclude_unset=True)

    if "name" in data:
        duplicate = db.scalar(
            select(AcademicYear.id).where(
                AcademicYear.school_id == user.school_id,
                AcademicYear.name == data["name"],
                AcademicYear.id != year.id,
            )
        )
        if duplicate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="السنة الدراسية موجودة"
            )

    start = data.get("start_date", year.start_date)
    end = data.get("end_date", year.end_date)
    if end < start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="تاريخ النهاية قبل تاريخ البداية",
        )

    if data.get("is_active") is True:
        db.execute(
            update(AcademicYear)
            .where(
                AcademicYear.school_id == user.school_id,
                AcademicYear.id != year.id,
                AcademicYear.is_active.is_(True),
            )
            .values(is_active=False)
        )

    before = snapshot(year, ["name", "start_date", "end_date", "is_active"])
    for field, value in data.items():
        setattr(year, field, value)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update",
        entity="academic_year",
        entity_id=str(year.id),
        before=before,
        after=snapshot(year, ["name", "start_date", "end_date", "is_active"]),
    )
    _commit(db, "السنة الدراسية موجودة")
    db.refresh(year)
    return year


@router.delete("/academic-years/{year_id}", response_model=Message)
def delete_year(
    year_id: int,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Message:
    year = _get_year(db, user.school_id, year_id)
    sections = db.scalar(
        select(func.count()).select_from(Section).where(Section.academic_year_id == year.id)
    ) or 0
    enrollments = db.scalar(
        select(func.count())
        .select_from(Enrollment)
        .where(Enrollment.academic_year_id == year.id)
    ) or 0
    if sections or enrollments:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="لا يمكن حذف سنة بها أقسام أو تسجيلات طلاب",
        )
    before = snapshot(year, ["name"])
    db.delete(year)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="academic_year",
        entity_id=str(year.id),
        before=before,
    )
    db.commit()
    return Message(detail="تم حذف السنة الدراسية")


# ================================================================ الفصول الدراسية
@router.get("/academic-years/{year_id}/terms", response_model=List[TermOut])
def list_terms(
    year_id: int,
    user: User = Depends(calendar_view),
    db: Session = Depends(get_db),
) -> List[Term]:
    year = _get_year(db, user.school_id, year_id)
    return list(db.scalars(select(Term).where(Term.academic_year_id == year.id).order_by(Term.seq)).all())


@router.post(
    "/academic-years/{year_id}/terms",
    response_model=TermOut,
    status_code=status.HTTP_201_CREATED,
)
def create_term(
    year_id: int,
    payload: TermCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Term:
    year = _get_year(db, user.school_id, year_id)
    duplicate = db.scalar(
        select(Term.id).where(Term.academic_year_id == year.id, Term.seq == payload.seq)
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="ترتيب الفصل مستخدم في نفس السنة"
        )

    term = Term(
        school_id=user.school_id,
        academic_year_id=year.id,
        name=payload.name,
        seq=payload.seq,
        start_date=payload.start_date,
        end_date=payload.end_date,
        weight=payload.weight,
    )
    db.add(term)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="term",
        entity_id=str(term.id),
        after=snapshot(term, ["name", "seq", "start_date", "end_date", "weight"]),
    )
    _commit(db, "ترتيب الفصل مستخدم في نفس السنة")
    db.refresh(term)
    return term


@router.patch("/terms/{term_id}", response_model=TermOut)
def update_term(
    term_id: int,
    payload: TermUpdate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Term:
    term = _get_term(db, user.school_id, term_id)
    data = payload.model_dump(exclude_unset=True)

    if "seq" in data:
        duplicate = db.scalar(
            select(Term.id).where(
                Term.academic_year_id == term.academic_year_id,
                Term.seq == data["seq"],
                Term.id != term.id,
            )
        )
        if duplicate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="ترتيب الفصل مستخدم في نفس السنة"
            )

    start = data.get("start_date", term.start_date)
    end = data.get("end_date", term.end_date)
    if end < start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="تاريخ النهاية قبل تاريخ البداية",
        )

    before = snapshot(term, ["name", "seq", "start_date", "end_date", "weight"])
    for field, value in data.items():
        setattr(term, field, value)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update",
        entity="term",
        entity_id=str(term.id),
        before=before,
        after=snapshot(term, ["name", "seq", "start_date", "end_date", "weight"]),
    )
    _commit(db, "ترتيب الفصل مستخدم في نفس السنة")
    db.refresh(term)
    return term


@router.delete("/terms/{term_id}", response_model=Message)
def delete_term(
    term_id: int,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Message:
    term = _get_term(db, user.school_id, term_id)
    before = snapshot(term, ["name", "seq"])
    db.delete(term)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="term",
        entity_id=str(term.id),
        before=before,
    )
    db.commit()
    return Message(detail="تم حذف الفصل الدراسي")


# ================================================================ الصفوف الدراسية
@router.get("/grade-levels", response_model=List[GradeLevelOut])
def list_levels(
    user: User = Depends(view), db: Session = Depends(get_db)
) -> List[GradeLevel]:
    return list(
        db.scalars(
            select(GradeLevel)
            .where(GradeLevel.school_id == user.school_id)
            .order_by(GradeLevel.seq, GradeLevel.id)
        ).all()
    )


@router.post("/grade-levels", response_model=GradeLevelOut, status_code=status.HTTP_201_CREATED)
def create_level(
    payload: GradeLevelCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> GradeLevel:
    duplicate = db.scalar(
        select(GradeLevel.id).where(
            GradeLevel.school_id == user.school_id, GradeLevel.name == payload.name
        )
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="الصف الدراسي موجود")

    level = GradeLevel(school_id=user.school_id, name=payload.name, seq=payload.seq)
    db.add(level)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="grade_level",
        entity_id=str(level.id),
        after=snapshot(level, ["name", "seq"]),
    )
    _commit(db, "الصف الدراسي موجود")
    db.refresh(level)
    return level


@router.patch("/grade-levels/{level_id}", response_model=GradeLevelOut)
def update_level(
    level_id: int,
    payload: GradeLevelUpdate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> GradeLevel:
    level = _get_level(db, user.school_id, level_id)
    data = payload.model_dump(exclude_unset=True)

    if "name" in data:
        duplicate = db.scalar(
            select(GradeLevel.id).where(
                GradeLevel.school_id == user.school_id,
                GradeLevel.name == data["name"],
                GradeLevel.id != level.id,
            )
        )
        if duplicate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="الصف الدراسي موجود"
            )

    before = snapshot(level, ["name", "seq"])
    for field, value in data.items():
        setattr(level, field, value)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update",
        entity="grade_level",
        entity_id=str(level.id),
        before=before,
        after=snapshot(level, ["name", "seq"]),
    )
    _commit(db, "الصف الدراسي موجود")
    db.refresh(level)
    return level


@router.delete("/grade-levels/{level_id}", response_model=Message)
def delete_level(
    level_id: int,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Message:
    level = _get_level(db, user.school_id, level_id)
    sections = db.scalar(
        select(func.count()).select_from(Section).where(Section.grade_level_id == level.id)
    ) or 0
    if sections:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="لا يمكن حذف صف به أقسام"
        )
    before = snapshot(level, ["name"])
    db.delete(level)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="grade_level",
        entity_id=str(level.id),
        before=before,
    )
    db.commit()
    return Message(detail="تم حذف الصف الدراسي")


# ================================================================ الأقسام
@router.get("/sections", response_model=List[SectionOut])
def list_sections(
    academic_year_id: Optional[int] = Query(default=None),
    grade_level_id: Optional[int] = Query(default=None),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> List[Section]:
    query = select(Section).where(Section.school_id == user.school_id)
    if academic_year_id is not None:
        query = query.where(Section.academic_year_id == academic_year_id)
    if grade_level_id is not None:
        query = query.where(Section.grade_level_id == grade_level_id)
    return list(db.scalars(query.order_by(Section.id)).all())


@router.post("/sections", response_model=SectionOut, status_code=status.HTTP_201_CREATED)
def create_section(
    payload: SectionCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Section:
    year = _get_year(db, user.school_id, payload.academic_year_id)
    _get_level(db, user.school_id, payload.grade_level_id)

    duplicate = db.scalar(
        select(Section.id).where(
            Section.academic_year_id == year.id,
            Section.grade_level_id == payload.grade_level_id,
            Section.name == payload.name,
        )
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="القسم موجود بالفعل")

    section = Section(
        school_id=user.school_id,
        academic_year_id=year.id,
        grade_level_id=payload.grade_level_id,
        name=payload.name,
        capacity=payload.capacity,
    )
    db.add(section)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="section",
        entity_id=str(section.id),
        after=snapshot(section, ["academic_year_id", "grade_level_id", "name", "capacity"]),
    )
    _commit(db, "القسم موجود بالفعل")
    db.refresh(section)
    return section


@router.patch("/sections/{section_id}", response_model=SectionOut)
def update_section(
    section_id: int,
    payload: SectionUpdate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Section:
    section = _get_section(db, user.school_id, section_id)
    data = payload.model_dump(exclude_unset=True)
    if "grade_level_id" in data and data["grade_level_id"] is not None:
        _get_level(db, user.school_id, data["grade_level_id"])

    new_level = data.get("grade_level_id", section.grade_level_id)
    new_name = data.get("name", section.name)
    duplicate = db.scalar(
        select(Section.id).where(
            Section.academic_year_id == section.academic_year_id,
            Section.grade_level_id == new_level,
            Section.name == new_name,
            Section.id != section.id,
        )
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="القسم موجود بالفعل")

    before = snapshot(section, ["grade_level_id", "name", "capacity"])
    for field, value in data.items():
        setattr(section, field, value)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update",
        entity="section",
        entity_id=str(section.id),
        before=before,
        after=snapshot(section, ["grade_level_id", "name", "capacity"]),
    )
    _commit(db, "القسم موجود بالفعل")
    db.refresh(section)
    return section


@router.delete("/sections/{section_id}", response_model=Message)
def delete_section(
    section_id: int,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Message:
    section = _get_section(db, user.school_id, section_id)
    enrollments = db.scalar(
        select(func.count()).select_from(Enrollment).where(Enrollment.section_id == section.id)
    ) or 0
    if enrollments:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="لا يمكن حذف قسم به طلاب مسجلون"
        )
    before = snapshot(section, ["name"])
    db.delete(section)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="section",
        entity_id=str(section.id),
        before=before,
    )
    db.commit()
    return Message(detail="تم حذف القسم")


# ================================================================ المواد
@router.get("/subjects", response_model=List[SubjectOut])
def list_subjects(
    grade_level_id: Optional[int] = Query(default=None),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> List[Subject]:
    query = select(Subject).where(Subject.school_id == user.school_id)
    if grade_level_id is not None:
        query = query.where(Subject.grade_level_id == grade_level_id)
    return list(db.scalars(query.order_by(Subject.name)).all())


@router.post("/subjects", response_model=SubjectOut, status_code=status.HTTP_201_CREATED)
def create_subject(
    payload: SubjectCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Subject:
    if payload.grade_level_id is not None:
        _get_level(db, user.school_id, payload.grade_level_id)
    duplicate = db.scalar(
        select(Subject.id).where(
            Subject.school_id == user.school_id, Subject.name == payload.name
        )
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="المادة موجودة بالفعل")

    subject = Subject(
        school_id=user.school_id,
        grade_level_id=payload.grade_level_id,
        name=payload.name,
        code=payload.code,
        weekly_periods=payload.weekly_periods,
        max_mark=payload.max_mark,
        pass_mark=payload.pass_mark,
    )
    db.add(subject)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="subject",
        entity_id=str(subject.id),
        after=snapshot(subject, ["name", "code", "grade_level_id", "weekly_periods", "max_mark", "pass_mark"]),
    )
    _commit(db, "المادة موجودة بالفعل")
    db.refresh(subject)
    return subject


@router.patch("/subjects/{subject_id}", response_model=SubjectOut)
def update_subject(
    subject_id: int,
    payload: SubjectUpdate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Subject:
    subject = _get_subject(db, user.school_id, subject_id)
    data = payload.model_dump(exclude_unset=True)
    if data.get("grade_level_id") is not None:
        _get_level(db, user.school_id, data["grade_level_id"])

    if "name" in data:
        duplicate = db.scalar(
            select(Subject.id).where(
                Subject.school_id == user.school_id,
                Subject.name == data["name"],
                Subject.id != subject.id,
            )
        )
        if duplicate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="المادة موجودة بالفعل"
            )

    max_mark = data.get("max_mark", float(subject.max_mark))
    pass_mark = data.get("pass_mark", float(subject.pass_mark))
    if pass_mark > max_mark:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="درجة النجاح لا يمكن أن تتجاوز الدرجة العظمى",
        )

    before = snapshot(subject, ["name", "code", "grade_level_id", "weekly_periods", "max_mark", "pass_mark"])
    for field, value in data.items():
        setattr(subject, field, value)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update",
        entity="subject",
        entity_id=str(subject.id),
        before=before,
        after=snapshot(subject, ["name", "code", "grade_level_id", "weekly_periods", "max_mark", "pass_mark"]),
    )
    _commit(db, "المادة موجودة بالفعل")
    db.refresh(subject)
    return subject


@router.delete("/subjects/{subject_id}", response_model=Message)
def delete_subject(
    subject_id: int,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Message:
    subject = _get_subject(db, user.school_id, subject_id)
    before = snapshot(subject, ["name"])
    db.delete(subject)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="subject",
        entity_id=str(subject.id),
        before=before,
    )
    db.commit()
    return Message(detail="تم حذف المادة")
