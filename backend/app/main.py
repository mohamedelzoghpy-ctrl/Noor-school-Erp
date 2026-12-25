import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    academic,
    attachments,
    attendance,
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
from app.core.config import get_settings, validate_runtime_settings

settings = get_settings()
validate_runtime_settings(settings)

API_PREFIX = "/api/v1"
_IS_PRODUCTION = (settings.environment or "").strip().lower() == "production"

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="نظام ERP مستقل لإدارة المدرسة — الطلاب، الحضور، الدرجات، الرسوم، الموظفون، النقل، المخزون، التقارير والبوابة.",
    docs_url=None if _IS_PRODUCTION else "/docs",
    redoc_url=None if _IS_PRODUCTION else "/redoc",
    openapi_url=None if _IS_PRODUCTION else "/openapi.json",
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


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
API_CSP = "default-src 'none'; frame-ancestors 'none'"


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    # JSON/API responses never need to load resources; docs pages keep their own asset policy.
    if request.url.path.startswith(API_PREFIX):
        response.headers.setdefault("Content-Security-Policy", API_CSP)
    return response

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
