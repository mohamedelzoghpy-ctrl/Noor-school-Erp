from __future__ import annotations

import mimetypes
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import get_db, require_permissions
from app.models import Attachment, User

router = APIRouter(prefix="/attachments", tags=["attachments"])

_ENTITY_TYPE_RE = re.compile(r"^[a-z][a-z0-9_]{0,29}$")
_ENTITY_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_READ_CHUNK = 1024 * 1024


def _upload_root() -> Path:
    return Path(get_settings().upload_dir or "uploads")


def _allowed_extensions() -> set[str]:
    raw = get_settings().upload_allowed_extensions or ""
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


@router.get("")
def list_attachments(
    entity_type: str,
    entity_id: str,
    current_user: User = Depends(require_permissions("attachments.view")),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = db.execute(
        select(Attachment).where(
            Attachment.school_id == current_user.school_id,
            Attachment.entity_type == entity_type,
            Attachment.entity_id == entity_id,
        )
    ).scalars().all()
    return [
        {
            "id": r.id,
            "entity_type": r.entity_type,
            "entity_id": r.entity_id,
            "filename": r.filename,
            "content_type": r.content_type,
            "size_bytes": r.size_bytes,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("", status_code=201)
async def upload_attachment(
    entity_type: str = Form(...),
    entity_id: str = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(require_permissions("attachments.manage")),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    if not _ENTITY_TYPE_RE.match(entity_type):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="نوع الكيان غير صالح"
        )
    if not _ENTITY_ID_RE.match(entity_id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="معرّف الكيان غير صالح"
        )

    original_name = Path(file.filename or "").name.strip()[:255]
    ext = Path(original_name).suffix.lower()
    allowed = _allowed_extensions()
    if not ext or ext not in allowed:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="نوع الملف غير مسموح به",
        )

    max_bytes = max(int(settings.upload_max_bytes or 0), 1)
    root = _upload_root()
    root.mkdir(parents=True, exist_ok=True)
    school_dir = root / str(current_user.school_id)
    school_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}{ext}"
    dest = school_dir / stored_name
    size = 0
    try:
        with dest.open("wb") as out:
            while True:
                chunk = await file.read(_READ_CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="حجم الملف يتجاوز الحد المسموح به",
                    )
                out.write(chunk)
    except Exception:
        dest.unlink(missing_ok=True)
        raise

    # Prefer the server-side mapping from the (whitelisted) extension over the
    # client-declared MIME type so a file cannot be served under a spoofed type.
    content_type = (
        mimetypes.guess_type(original_name)[0]
        or (file.content_type or "").strip()
        or "application/octet-stream"
    )[:100]
    att = Attachment(
        school_id=current_user.school_id,
        entity_type=entity_type,
        entity_id=entity_id,
        filename=original_name or stored_name,
        content_type=content_type,
        size_bytes=size,
        storage_path=str(dest),
        uploaded_by=current_user.id,
    )
    db.add(att)
    db.commit()
    db.refresh(att)
    return {"id": att.id, "filename": att.filename, "size_bytes": att.size_bytes}


@router.get("/{attachment_id}/download")
def download_attachment(
    attachment_id: int,
    current_user: User = Depends(require_permissions("attachments.view")),
    db: Session = Depends(get_db),
):
    att = db.get(Attachment, attachment_id)
    if not att or att.school_id != current_user.school_id:
        raise HTTPException(status_code=404, detail="Not found")
    path = Path(att.storage_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="File missing")
    return FileResponse(
        path,
        filename=att.filename,
        media_type=att.content_type or "application/octet-stream",
        content_disposition_type="attachment",
    )


@router.delete("/{attachment_id}", status_code=204, response_model=None)
def delete_attachment(
    attachment_id: int,
    current_user: User = Depends(require_permissions("attachments.manage")),
    db: Session = Depends(get_db),
) -> None:
    att = db.get(Attachment, attachment_id)
    if not att or att.school_id != current_user.school_id:
        raise HTTPException(status_code=404, detail="Not found")
    try:
        Path(att.storage_path).unlink(missing_ok=True)
    except Exception:
        pass
    db.delete(att)
    db.commit()
