from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import get_db, require_permissions
from app.models import Attachment, User

router = APIRouter(prefix="/attachments", tags=["attachments"])


def _upload_root() -> Path:
    return Path(get_settings().upload_dir or "uploads")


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
    root = _upload_root()
    root.mkdir(parents=True, exist_ok=True)
    school_dir = root / str(current_user.school_id)
    school_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "").suffix
    stored_name = f"{uuid.uuid4().hex}{ext}"
    dest = school_dir / stored_name
    size = 0
    with dest.open("wb") as out:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            size += len(chunk)
    att = Attachment(
        school_id=current_user.school_id,
        entity_type=entity_type,
        entity_id=entity_id,
        filename=file.filename or stored_name,
        content_type=file.content_type,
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
    return FileResponse(path, filename=att.filename, media_type=att.content_type or "application/octet-stream")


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