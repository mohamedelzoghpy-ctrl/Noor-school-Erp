from __future__ import annotations

from typing import Dict, List, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Permission, Role, RolePermission, School, User

PERMISSION_CATALOG: List[Tuple[str, str, str]] = [
    ("users.view", "users", "عرض المستخدمين"),
    ("users.manage", "users", "إدارة المستخدمين"),
    ("academic.view", "academic", "عرض البيانات الأكاديمية"),
    ("academic.manage", "academic", "إدارة البيانات الأكاديمية"),
    ("students.view", "students", "عرض الطلاب"),
    ("students.manage", "students", "إدارة الطلاب"),
    ("attachments.view", "attachments", "عرض المرفقات"),
    ("attachments.manage", "attachments", "إدارة المرفقات"),
    ("timetable.view", "timetable", "عرض الجدول الدراسي"),
    ("timetable.manage", "timetable", "إدارة الجدول الدراسي"),
    ("attendance.view", "attendance", "عرض الحضور"),
    ("attendance.manage", "attendance", "تسجيل الحضور"),
    ("grades.view", "grades", "عرض الدرجات والنتائج"),
    ("grades.manage", "grades", "إدارة التقييمات والدرجات"),
    ("fees.view", "fees", "عرض الرسوم والفواتير"),
    ("fees.manage", "fees", "إدارة الرسوم والفواتير"),
    ("accounting.view", "accounting", "عرض القيود المحاسبية"),
    ("accounting.manage", "accounting", "إعداد القيود المحاسبية"),
    ("staff.view", "staff", "عرض الموظفين"),
    ("staff.manage", "staff", "إدارة الموظفين"),
    ("payroll.view", "payroll", "عرض الرواتب"),
    ("payroll.manage", "payroll", "إدارة الرواتب"),
    ("transport.view", "transport", "عرض النقل المدرسي"),
    ("transport.manage", "transport", "إدارة النقل المدرسي"),
    ("inventory.view", "inventory", "عرض المخزون"),
    ("inventory.manage", "inventory", "إدارة المخزون"),
    ("reports.view", "reports", "عرض التقارير واللوحة"),
    ("notifications.manage", "notifications", "إرسال الإشعارات"),
    ("portal.access", "portal", "الدخول إلى بوابة ولي الأمر والطالب"),
]

ALL_PERMISSIONS = [code for code, _, _ in PERMISSION_CATALOG]

ROLE_TEMPLATES: Dict[str, Tuple[str, List[str]]] = {
    "admin": ("مدير المدرسة", ALL_PERMISSIONS),
    "registrar": (
        "شؤون الطلاب",
        [
            "students.view",
            "students.manage",
            "academic.view",
            "academic.manage",
            "timetable.view",
            "timetable.manage",
            "attendance.view",
            "attendance.manage",
            "grades.view",
            "fees.view",
            "fees.manage",
            "staff.view",
            "transport.view",
            "transport.manage",
            "inventory.view",
            "attachments.view",
            "attachments.manage",
            "reports.view",
        ],
    ),
    "teacher": (
        "معلم",
        [
            "students.view",
            "academic.view",
            "timetable.view",
            "attendance.view",
            "attendance.manage",
            "grades.view",
            "fees.view",
            "staff.view",
            "attachments.view",
        ],
    ),
    "accountant": (
        "محاسب",
        [
            "students.view",
            "fees.view",
            "accounting.view",
            "accounting.manage",
            "staff.view",
            "payroll.view",
            "payroll.manage",
            "inventory.view",
            "inventory.manage",
            "attachments.view",
            "attachments.manage",
            "reports.view",
        ],
    ),
    "guardian": ("ولي أمر", ["portal.access"]),
}


def sync_permissions(db: Session) -> Dict[str, Permission]:
    """ينشئ الصلاحيات الناقصة في الكتالوج العام."""
    existing = {p.code: p for p in db.scalars(select(Permission)).all()}
    for code, module, name_ar in PERMISSION_CATALOG:
        if code not in existing:
            permission = Permission(code=code, module=module, name_ar=name_ar)
            db.add(permission)
            existing[code] = permission
    db.flush()
    return existing


def create_school_with_admin(
    db: Session,
    *,
    school_name: str,
    school_code: str,
    admin_username: str,
    admin_password: str,
    admin_full_name: str,
) -> Tuple[School, User]:
    """ينشئ مدرسة جديدة مع الأدوار النظامية ومديرها العام."""
    permissions = sync_permissions(db)

    school = School(name=school_name, code=school_code)
    db.add(school)
    db.flush()

    roles: Dict[str, Role] = {}
    for role_code, (role_name, codes) in ROLE_TEMPLATES.items():
        role = Role(school_id=school.id, code=role_code, name=role_name, is_system=True)
        db.add(role)
        db.flush()
        for code in codes:
            db.add(RolePermission(role_id=role.id, permission_id=permissions[code].id))
        roles[role_code] = role

    admin = User(
        school_id=school.id,
        role_id=roles["admin"].id,
        username=admin_username,
        full_name=admin_full_name,
        password_hash=hash_password(admin_password),
        is_active=True,
        must_change_password=False,
    )
    db.add(admin)
    db.flush()
    return school, admin
