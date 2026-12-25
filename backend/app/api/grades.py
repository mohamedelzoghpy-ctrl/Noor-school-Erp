from __future__ import annotations

from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import require_permissions
from app.core.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, paginate
from app.db.session import get_db
from app.models import (
    Assessment,
    AssessmentCategory,
    Enrollment,
    Grade,
    GradeConfig,
    Section,
    Student,
    Subject,
    Term,
    TermResult,
    User,
)
from app.schemas.common import Message
from app.schemas.grades import (
    AssessmentCreate,
    AssessmentGradeSaveRequest,
    AssessmentGradesOut,
    AssessmentOut,
    AssessmentUpdate,
    CategoryCreate,
    CategoryOut,
    GradeConfigCreate,
    GradeConfigOut,
    GradeSheetOut,
    RecalculateResponse,
    TermResultRow,
    TermResultsOut,
)
from app.services.audit import record_audit

router = APIRouter(tags=["grades"])

view = require_permissions("grades.view")
manage = require_permissions("grades.manage")


# ================================================================ مساعدات
def _get_term(db: Session, school_id: int, term_id: int) -> Term:
    term = db.get(Term, term_id)
    if term is None or term.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الفصل الدراسي غير موجود")
    return term


def _get_category(db: Session, school_id: int, category_id: int) -> AssessmentCategory:
    category = db.get(AssessmentCategory, category_id)
    if category is None or category.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="فئة التقييم غير موجودة")
    return category


def _get_assessment(db: Session, school_id: int, assessment_id: int) -> Assessment:
    assessment = db.get(Assessment, assessment_id)
    if assessment is None or assessment.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="التقييم غير موجود")
    return assessment


def _grade_configs(db: Session, school_id: int) -> List[GradeConfig]:
    return list(
        db.scalars(
            select(GradeConfig)
            .where(GradeConfig.school_id == school_id)
            .order_by(GradeConfig.min_score.desc())
        ).all()
    )


def _letter_for(
    score: Optional[Decimal], configs: List[GradeConfig]
) -> Tuple[Optional[str], Optional[bool]]:
    """يحوّل النسبة المئوية إلى تقدير حسب توزيع التقديرات."""
    if score is None:
        return None, None
    value = float(score)
    for config in configs:
        if float(config.min_score) <= value <= float(config.max_score):
            return config.letter, value >= 50
    # توزيع غير مُكمل: نأخذ أول تقدير ونكمل لتجنب نتيجة بلا وسم
    return (configs[0].letter if configs else None), value >= 50


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _enrolled_students(
    db: Session, school_id: int, academic_year_id: int, section_id: Optional[int]
) -> List[Tuple[Enrollment, Student]]:
    query = (
        select(Enrollment, Student)
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            Enrollment.school_id == school_id,
            Enrollment.academic_year_id == academic_year_id,
            Enrollment.status == "active",
            Student.deleted_at.is_(None),
        )
    )
    if section_id is not None:
        query = query.where(Enrollment.section_id == section_id)
    return list(db.execute(query.order_by(Student.full_name, Student.id)).all())


def _term_assessments(
    db: Session, school_id: int, academic_year_id: int, term_id: int, subject_id: Optional[int] = None
) -> List[Assessment]:
    query = select(Assessment).where(
        Assessment.school_id == school_id,
        Assessment.academic_year_id == academic_year_id,
        Assessment.term_id == term_id,
    )
    if subject_id is not None:
        query = query.where(Assessment.subject_id == subject_id)
    return list(db.scalars(query.order_by(Assessment.id)).all())


# ================================================================ فئات التقييم
@router.get("/terms/{term_id}/categories", response_model=List[CategoryOut])
def list_categories(
    term_id: int, user: User = Depends(view), db: Session = Depends(get_db)
) -> List[AssessmentCategory]:
    term = _get_term(db, user.school_id, term_id)
    return list(
        db.scalars(
            select(AssessmentCategory)
            .where(
                AssessmentCategory.school_id == user.school_id,
                AssessmentCategory.academic_year_id == term.academic_year_id,
                AssessmentCategory.term_id == term.id,
            )
            .order_by(AssessmentCategory.seq, AssessmentCategory.id)
        ).all()
    )


@router.post(
    "/terms/{term_id}/categories",
    response_model=CategoryOut,
    status_code=status.HTTP_201_CREATED,
)
def create_category(
    term_id: int, payload: CategoryCreate, user: User = Depends(manage), db: Session = Depends(get_db)
) -> AssessmentCategory:
    term = _get_term(db, user.school_id, term_id)
    duplicate = db.scalar(
        select(AssessmentCategory.id).where(
            AssessmentCategory.school_id == user.school_id,
            AssessmentCategory.academic_year_id == term.academic_year_id,
            AssessmentCategory.term_id == term.id,
            AssessmentCategory.name == payload.name,
        )
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="فئة التقييم موجودة بالفعل")
    category = AssessmentCategory(
        school_id=user.school_id,
        academic_year_id=term.academic_year_id,
        term_id=term.id,
        name=payload.name,
        seq=payload.seq,
        weight=payload.weight,
    )
    db.add(category)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="assessment_category",
        entity_id=str(category.id),
        after={"name": category.name, "weight": str(category.weight)},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="فئة التقييم موجودة بالفعل") from exc
    db.refresh(category)
    return category


# ================================================================ الاختبارات
@router.get("/categories/{category_id}/assessments", response_model=List[AssessmentOut])
def list_assessments(
    category_id: int, user: User = Depends(view), db: Session = Depends(get_db)
) -> List[Assessment]:
    category = _get_category(db, user.school_id, category_id)
    return list(
        db.scalars(
            select(Assessment)
            .where(Assessment.school_id == user.school_id, Assessment.category_id == category.id)
            .order_by(Assessment.id)
        ).all()
    )


@router.post("/categories/{category_id}/assessments", response_model=AssessmentOut, status_code=status.HTTP_201_CREATED)
def create_assessment(
    category_id: int, payload: AssessmentCreate, user: User = Depends(manage), db: Session = Depends(get_db)
) -> Assessment:
    category = _get_category(db, user.school_id, category_id)
    subject = db.get(Subject, payload.subject_id)
    if subject is None or subject.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المادة غير موجودة")

    term = _get_term(db, user.school_id, category.term_id)
    if payload.code:
        duplicate = db.scalar(
            select(Assessment.id).where(
                Assessment.school_id == user.school_id,
                Assessment.category_id == category.id,
                Assessment.code == payload.code,
            )
        )
        if duplicate:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="رمز التقييم مستخدم في هذه الفئة")

    assessment = Assessment(
        school_id=user.school_id,
        academic_year_id=term.academic_year_id,
        term_id=term.id,
        category_id=category.id,
        subject_id=payload.subject_id,
        code=payload.code,
        name=payload.name,
        assessment_type=payload.assessment_type,
        max_mark=payload.max_mark,
        pass_mark=payload.pass_mark,
        is_published=payload.is_published,
        assessment_date=payload.assessment_date,
    )
    db.add(assessment)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="assessment",
        entity_id=str(assessment.id),
        after={"name": assessment.name, "max_mark": str(assessment.max_mark), "subject_id": assessment.subject_id},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="رمز التقييم مستخدم في هذه الفئة") from exc
    db.refresh(assessment)
    return assessment


@router.patch("/assessments/{assessment_id}", response_model=AssessmentOut)
def update_assessment(
    assessment_id: int, payload: AssessmentUpdate, user: User = Depends(manage), db: Session = Depends(get_db)
) -> Assessment:
    assessment = _get_assessment(db, user.school_id, assessment_id)
    data = payload.model_dump(exclude_unset=True)
    if "category_id" in data:
        _get_category(db, user.school_id, data["category_id"])
    if "subject_id" in data:
        subject = db.get(Subject, data["subject_id"])
        if subject is None or subject.school_id != user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المادة غير موجودة")

    max_mark = data.get("max_mark", assessment.max_mark)
    pass_mark = data.get("pass_mark", assessment.pass_mark)
    if pass_mark > max_mark:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="درجة النجاح لا يمكن أن تتجاوز الدرجة العظمى",
        )

    before = {"name": assessment.name, "max_mark": str(assessment.max_mark), "pass_mark": str(assessment.pass_mark)}
    for field, value in data.items():
        setattr(assessment, field, value)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update",
        entity="assessment",
        entity_id=str(assessment.id),
        before=before,
        after={"name": assessment.name, "max_mark": str(assessment.max_mark), "pass_mark": str(assessment.pass_mark)},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="رمز التقييم مستخدم") from exc
    db.refresh(assessment)
    return assessment


@router.delete("/assessments/{assessment_id}", response_model=None)
def delete_assessment(
    assessment_id: int, user: User = Depends(manage), db: Session = Depends(get_db)
):
    """يحذف التقييم والدرجات المرتبطة به. يُنصح بتحويله إلى غير منشور أولًا."""
    assessment = _get_assessment(db, user.school_id, assessment_id)
    grade_count = db.scalar(
        select(func.count()).select_from(Grade).where(Grade.assessment_id == assessment.id)
    ) or 0
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="assessment",
        entity_id=str(assessment.id),
        before={"name": assessment.name, "grades": grade_count},
    )
    db.delete(assessment)
    db.commit()
    return None


# ================================================================ رصد درجات اختبار واحد
@router.get("/assessments/{assessment_id}/grades", response_model=AssessmentGradesOut)
def get_assessment_grades(
    assessment_id: int, user: User = Depends(view), db: Session = Depends(get_db)
) -> AssessmentGradesOut:
    assessment = _get_assessment(db, user.school_id, assessment_id)
    rows = db.execute(
        select(Grade, Enrollment, Student)
        .join(Enrollment, Enrollment.student_id == Grade.student_id)
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            Grade.school_id == user.school_id,
            Grade.assessment_id == assessment.id,
            Enrollment.academic_year_id == assessment.academic_year_id,
            Enrollment.status == "active",
            Student.deleted_at.is_(None),
        )
    ).all()
    return AssessmentGradesOut(
        assessment=AssessmentOut.model_validate(assessment),
        entries=[
            {
                "student_id": student.id,
                "student_no": student.student_no,
                "full_name": student.full_name,
                "score": grade.score,
                "comments": grade.comments,
            }
            for grade, _, student in rows
        ],
    )


@router.put("/assessments/{assessment_id}/grades", response_model=AssessmentGradesOut)
def save_assessment_grades(
    assessment_id: int,
    payload: AssessmentGradeSaveRequest,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> AssessmentGradesOut:
    """حفظ جماعي لدرجات اختبار واحد: إدراج الجديد وتحديث الموجود."""
    assessment = _get_assessment(db, user.school_id, assessment_id)

    existing = {
        row.student_id: row
        for row in db.scalars(
            select(Grade).where(
                Grade.school_id == user.school_id,
                Grade.assessment_id == assessment.id,
            )
        ).all()
    }
    seen = set()
    for entry in payload.entries:
        if entry.student_id in seen:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="طالب مكرر في الطلب")
        seen.add(entry.student_id)
        if entry.score is not None and entry.score > assessment.max_mark:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="الدرجة أكبر من الدرجة العظمى للاختبار",
            )

    if seen:
        enrolled = set(
            db.scalars(
                select(Enrollment.student_id).where(
                    Enrollment.school_id == user.school_id,
                    Enrollment.academic_year_id == assessment.academic_year_id,
                    Enrollment.status == "active",
                    Enrollment.student_id.in_(list(seen)),
                )
            ).all()
        )
        missing = seen - enrolled
        if missing:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="طالب غير مسجل في هذه السنة الدراسية",
            )

    for entry in payload.entries:
        grade = existing.get(entry.student_id)
        if grade is not None:
            grade.score = entry.score
            grade.comments = entry.comments
            grade.recorded_at = _now()
        else:
            db.add(
                Grade(
                    school_id=user.school_id,
                    academic_year_id=assessment.academic_year_id,
                    term_id=assessment.term_id,
                    student_id=entry.student_id,
                    subject_id=assessment.subject_id,
                    assessment_id=assessment.id,
                    score=entry.score,
                    comments=entry.comments,
                )
            )

    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="save_grades",
        entity="assessment",
        entity_id=str(assessment.id),
        after={"entries": len(payload.entries)},
    )
    db.commit()
    return get_assessment_grades(assessment.id, user=user, db=db)


# ================================================================ صفيف درجات القسم
@router.get("/sections/{section_id}/grades", response_model=List[GradeSheetOut])
def get_class_grade_sheet(
    section_id: int,
    academic_year_id: int = Query(...),
    term_id: int = Query(...),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> List[GradeSheetOut]:
    """درجات كل طالب في القسم مقابل كل اختبارات الفصل في الفصل الدراسي."""
    section = db.get(Section, section_id)
    if section is None or section.school_id != user.school_id or section.academic_year_id != academic_year_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="القسم غير موجود")

    _get_term(db, user.school_id, term_id)
    assessments = _term_assessments(db, user.school_id, academic_year_id, term_id)
    assessment_ids = [assessment.id for assessment in assessments]
    if not assessment_ids:
        return []

    enrollments = _enrolled_students(db, user.school_id, academic_year_id, section_id)
    if not enrollments:
        return []

    grades = db.scalars(
        select(Grade).where(
            Grade.school_id == user.school_id,
            Grade.assessment_id.in_(assessment_ids),
            Grade.student_id.in_([enrollment.student_id for enrollment, _ in enrollments]),
        )
    ).all()
    by_student: Dict[int, Dict[int, Optional[Decimal]]] = {}
    for grade in grades:
        by_student.setdefault(grade.student_id, {})[grade.assessment_id] = grade.score

    return [
        GradeSheetOut(
            student_id=student.id,
            student_no=student.student_no,
            full_name=student.full_name,
            section_id=section.id,
            assessments={assessment_id: by_student.get(student.id, {}).get(assessment_id) for assessment_id in assessment_ids},
        )
        for _, student in enrollments
    ]


# ================================================================ توزيع التقديرات
@router.get("/grade-configs", response_model=List[GradeConfigOut])
def list_grade_configs(user: User = Depends(view), db: Session = Depends(get_db)) -> List[GradeConfig]:
    return _grade_configs(db, user.school_id)


@router.post("/grade-configs", response_model=GradeConfigOut, status_code=status.HTTP_201_CREATED)
def create_grade_config(
    payload: GradeConfigCreate, user: User = Depends(manage), db: Session = Depends(get_db)
) -> GradeConfig:
    duplicate = db.scalar(
        select(GradeConfig.id).where(
            GradeConfig.school_id == user.school_id, GradeConfig.letter == payload.letter
        )
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="رمز التقدير مستخدم بالفعل")

    config = GradeConfig(
        school_id=user.school_id,
        name=payload.name,
        min_score=payload.min_score,
        max_score=payload.max_score,
        letter=payload.letter,
        label_ar=payload.label_ar,
    )
    db.add(config)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="grade_config",
        entity_id=str(config.id),
        after={"letter": config.letter, "min_score": str(config.min_score), "max_score": str(config.max_score)},
    )
    db.commit()
    db.refresh(config)
    return config


@router.delete("/grade-configs/{config_id}", response_model=Message)
def delete_grade_config(
    config_id: int, user: User = Depends(manage), db: Session = Depends(get_db)
) -> Message:
    """يحذف توزيع تقدير. الحذف لا يمسح النتائج المحسوبة السابقة."""
    config = db.get(GradeConfig, config_id)
    if config is None or config.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="توزيع التقديرات غير موجود")
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="grade_config",
        entity_id=str(config.id),
        before={"letter": config.letter},
    )
    db.delete(config)
    db.commit()
    return Message(detail="تم حذف التقدير")


# ================================================================ نتائج الفصل وإعادة الحساب
_RESULT_BATCH_SIZE = 1000


def _compute_term_results(
    db: Session, school_id: int, academic_year_id: int, term_id: int
) -> Tuple[int, int]:
    """يحسب نتيجة كل طالب ومادة في الفصل الدراسي.

    الدرجة المرجّحة = مجموع (درجة الطالب × وزن فئته) ÷ مجموع أوزان
    الفئات التي تحمل درجات لهذه المادة. الفئات الفارغة لا تدخل المقام،
    فيبقى الطالب بنتيجة مفتوحة (missing_grades) وليس متوسطًا مقلوبًا.
    يعيد (عدد النتائج المُحدَّثة، عدد النتائج المفتوحة).

    الأداء: تُقرأ الدرجات والنتائج السابقة باستعلامين مجمّعين، ثم تُكتب
    النتائج الجديدة/المعدّلة بدفعات (executemany) بدل استعلام لكل طالب×مادة.
    """
    _get_term(db, school_id, term_id)
    categories = list(
        db.scalars(
            select(AssessmentCategory).where(
                AssessmentCategory.school_id == school_id,
                AssessmentCategory.academic_year_id == academic_year_id,
                AssessmentCategory.term_id == term_id,
            )
        ).all()
    )
    if not categories:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="لا توجد فئات تقييم لهذا الفصل الدراسي",
        )

    assessments = _term_assessments(db, school_id, academic_year_id, term_id)
    if not assessments:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="لا توجد تقييمات لهذا الفصل الدراسي",
        )

    configs = _grade_configs(db, school_id)
    subject_ids = sorted({assessment.subject_id for assessment in assessments if assessment.subject_id is not None})
    enrollments = _enrolled_students(db, school_id, academic_year_id, None)
    student_ids = [enrollment.student_id for enrollment, _ in enrollments]
    if not student_ids or not subject_ids:
        return 0, 0

    # اقرأ الدرجات مرة واحدة بدلًا من استعلام لكل طالب
    grade_rows = db.execute(
        select(Grade.student_id, Grade.subject_id, Grade.assessment_id, Grade.score).where(
            Grade.school_id == school_id,
            Grade.term_id == term_id,
            Grade.student_id.in_(student_ids),
            Grade.subject_id.in_(subject_ids),
        )
    ).all()
    grades_by_key: Dict[Tuple[int, int, int], Optional[Decimal]] = {
        (student_id, subject_id, assessment_id): score
        for student_id, subject_id, assessment_id, score in grade_rows
    }

    # اقرأ مفاتيح النتائج الموجودة مرة واحدة لتفادي SELECT لكل (طالب × مادة)
    existing_ids: Dict[Tuple[int, int], int] = {
        (student_id, subject_id): result_id
        for student_id, subject_id, result_id in db.execute(
            select(
                TermResult.student_id, TermResult.subject_id, TermResult.id
            ).where(
                TermResult.school_id == school_id,
                TermResult.term_id == term_id,
                TermResult.student_id.in_(student_ids),
            )
        ).all()
    }

    assessments_by_subject: Dict[int, List[Assessment]] = {}
    for assessment in assessments:
        if assessment.subject_id is not None:
            assessments_by_subject.setdefault(assessment.subject_id, []).append(assessment)

    weight_by_category = {category.id: Decimal(str(category.weight)) for category in categories}
    inserts: List[dict] = []
    updates: List[dict] = []
    updated = 0
    incomplete = 0

    for enrollment, _student in enrollments:
        student_id = enrollment.student_id
        for subject_id in subject_ids:
            subject_assessments = assessments_by_subject.get(subject_id, [])
            if not subject_assessments:
                continue

            weighted_total = Decimal("0")
            weight_taken = Decimal("0")
            assessed = 0
            for assessment in subject_assessments:
                weight = weight_by_category.get(assessment.category_id, Decimal("0"))
                if weight == 0:
                    continue
                score = grades_by_key.get((student_id, subject_id, assessment.id))
                if score is None:
                    continue
                # اجمع الوزن فقط للفئات التي تحمل درجات للطالب هذه المادة.
                # النتيجة = مجموع (الدرجة × الوزن) ÷ مجموع أوزان الفئات الممتلئة.
                weighted_total += Decimal(str(score)) * weight
                weight_taken += weight
                assessed += 1

            if assessed == 0 or weight_taken == 0:
                incomplete += 1
                continue

            percentage = (weighted_total / weight_taken).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            letter, is_pass = _letter_for(percentage, configs)
            computed_at = _now()
            values = {
                "weighted_score": percentage,
                "letter": letter,
                "is_pass": is_pass,
                "computed_at": computed_at,
                "updated_at": computed_at,
                "calculations": {
                    "weighted_total": str(weighted_total),
                    "category_weight": str(weight_taken),
                    "assessed": assessed,
                },
            }
            existing_id = existing_ids.get((student_id, subject_id))
            if existing_id is None:
                inserts.append(
                    {
                        "school_id": school_id,
                        "academic_year_id": academic_year_id,
                        "term_id": term_id,
                        "student_id": student_id,
                        "subject_id": subject_id,
                        **values,
                    }
                )
            else:
                updates.append({"id": existing_id, **values})
            updated += 1

    for start in range(0, len(updates), _RESULT_BATCH_SIZE):
        db.execute(update(TermResult), updates[start : start + _RESULT_BATCH_SIZE])
    for start in range(0, len(inserts), _RESULT_BATCH_SIZE):
        db.execute(insert(TermResult), inserts[start : start + _RESULT_BATCH_SIZE])

    db.commit()
    return updated, incomplete


@router.post("/terms/{term_id}/results/recalculate", response_model=RecalculateResponse)
def recalculate_results(
    term_id: int,
    academic_year_id: Optional[int] = Query(default=None),
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> RecalculateResponse:
    """يعيد حساب نتائج جميع الطلاب والمواد للفصل الدراسي بعد رصد درجات أو تغيير الأوزان."""
    term = _get_term(db, user.school_id, term_id)
    # السنة الافتراضية هي سنة الفصل؛ يُمرَّر المعامل فقط للتحقق التفصيلي
    year_id = academic_year_id or term.academic_year_id
    if year_id != term.academic_year_id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="الفصل لا يتبع هذه السنة الدراسية")
    academic_year_id = year_id
    updated, incomplete = _compute_term_results(db, user.school_id, academic_year_id, term_id)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="recalculate_results",
        entity="term",
        entity_id=str(term.id),
        after={"updated": updated, "incomplete": incomplete},
    )
    db.commit()
    return RecalculateResponse(
        academic_year_id=academic_year_id,
        term_id=term_id,
        updated=updated,
        missing_grades=incomplete,
    )


@router.get("/terms/{term_id}/results", response_model=TermResultsOut)
def list_results(
    term_id: int,
    academic_year_id: int = Query(...),
    subject_id: Optional[int] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> TermResultsOut:
    """النتائج المحسوبة لطلاب الفصل الدراسي، مع خيار تضييقها على مادة.

    الصفحات: ``page``/``page_size`` (افتراضي 100، أقصى 500) و``total`` في الرد.
    """
    _get_term(db, user.school_id, term_id)
    if subject_id is not None:
        subject = db.get(Subject, subject_id)
        if subject is None or subject.school_id != user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المادة غير موجودة")

    query = (
        select(TermResult, Student, Subject)
        .join(Student, Student.id == TermResult.student_id)
        .join(Subject, Subject.id == TermResult.subject_id)
        .where(
            TermResult.school_id == user.school_id,
            TermResult.term_id == term_id,
            TermResult.academic_year_id == academic_year_id,
        )
    )
    if subject_id is not None:
        query = query.where(TermResult.subject_id == subject_id)
    rows, total = paginate(
        db,
        query,
        page,
        page_size,
        Student.full_name,
        Student.id,
        Subject.name,
        Subject.id,
    )

    return TermResultsOut(
        academic_year_id=academic_year_id,
        term_id=term_id,
        subject_id=subject_id,
        total=total,
        page=page,
        page_size=page_size,
        rows=[
            TermResultRow(
                student_id=student.id,
                student_no=student.student_no,
                full_name=student.full_name,
                subject_id=result.subject_id,
                subject_name=subject.name,
                weighted_score=result.weighted_score,
                letter=result.letter,
                is_pass=result.is_pass,
            )
            for result, student, subject in rows
        ],
    )
