import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    academic,
    attendance,
    attachments,
    audit,
    auth,
    fees,
    grades,
    hr,
    inventory,
    notifications,
    payments,
    portal,
    reports,
    staff,
    students,
    timetable,
    transport,
    users,
)
from app.api.health import router as health_router
from app.core.config import get_settings

settings = get_settings()

if settings.environment == "production" and settings.jwt_secret == "dev-insecure-secret-change-me":
    raise RuntimeError("JWT_SECRET must be changed in production")

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="نظام ERP مستقل لإدارة المدرسة — الطلاب، الحضور، الدرجات، الرسوم، الموظفون، النقل، المخزون، التقارير والبوابة.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response

API_PREFIX = "/api/v1"
app.include_router(health_router, prefix=API_PREFIX)
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(audit.router, prefix=API_PREFIX)
app.include_router(attachments.router, prefix=API_PREFIX)
app.include_router(users.router, prefix=API_PREFIX)
app.include_router(academic.router, prefix=API_PREFIX)
app.include_router(students.router, prefix=API_PREFIX)
app.include_router(staff.router, prefix=API_PREFIX)
app.include_router(hr.router, prefix=API_PREFIX)
app.include_router(timetable.router, prefix=API_PREFIX)
app.include_router(attendance.router, prefix=API_PREFIX)
app.include_router(grades.router, prefix=API_PREFIX)
app.include_router(fees.router, prefix=API_PREFIX)
app.include_router(transport.router, prefix=API_PREFIX)
app.include_router(inventory.router, prefix=API_PREFIX)
app.include_router(reports.router, prefix=API_PREFIX)
app.include_router(notifications.router, prefix=API_PREFIX)
app.include_router(payments.router, prefix=API_PREFIX)
app.include_router(portal.router, prefix=API_PREFIX)


@app.get("/", tags=["meta"])
def root() -> dict:
    return {
        "app": settings.app_name,
        "version": settings.app_version,
        "docs": "/docs",
        "health": "/api/v1/health",
    }
