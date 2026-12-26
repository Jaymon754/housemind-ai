"""Image upload, analysis and protected image serving."""
from __future__ import annotations

import secrets

from sqlalchemy import delete
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from ..core.config import settings
from ..core.database import ImageDeletion, ImageGrant, ObjectOwnership, SessionLocal, VisionConsent
from ..core.ownership import GRANT_LIFETIME, issue_image_grant, claim_object, owns_object, request_owner
from ..services.vision_service import VisionError, get_vision_service
from .deps import enforce_rate

router = APIRouter(prefix="/vision", tags=["vision"])


class AnalyzeBody(BaseModel):
    image_id: str = Field(..., min_length=6, max_length=40)


def _store_image(owner: str, content: bytes, content_type: str, filename: str, remote_consent: bool) -> dict:
    result = get_vision_service().ingest(content, content_type, filename)
    with SessionLocal() as db:
        scope = get_vision_service().consent_scope() if remote_consent else None
        claim_object(db, owner, "image", result["image_id"], remote_consent=bool(scope))
        if scope:
            db.add(VisionConsent(image_id=result["image_id"], destination=scope))
        db.commit()
    return result


@router.post("/upload")
async def upload(request: Request, file: UploadFile = File(...), remote_consent: bool = Form(False)) -> dict:
    enforce_rate(request, "vision", limit=20)
    content = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    try:
        return await run_in_threadpool(
            _store_image, request_owner(request), content, file.content_type or "", file.filename or "upload.jpg", remote_consent,
        )
    except VisionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/analyze")
def analyze(payload: AnalyzeBody, request: Request) -> dict:
    enforce_rate(request, "vision_analysis", limit=12)
    if not owns_object(request_owner(request), "image", payload.image_id):
        raise HTTPException(status_code=404, detail="图片不存在")
    try:
        return get_vision_service().analyze(payload.image_id)
    except VisionError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/mcp-grant")
def grant(payload: AnalyzeBody, request: Request) -> JSONResponse:
    enforce_rate(request, "vision_grant", limit=12)
    owner = request_owner(request)
    if not owns_object(owner, "image", payload.image_id) or not get_vision_service().get_cached(payload.image_id):
        raise HTTPException(status_code=404, detail="请先完成图片分析")
    return JSONResponse({
        "authorization_code": issue_image_grant(owner, payload.image_id),
        "expires_in": GRANT_LIFETIME,
    }, headers={"Cache-Control": "private, no-store"})


@router.delete("/images/{image_id}")
def remove_image(image_id: str, request: Request) -> dict:
    owner = request_owner(request)
    with SessionLocal() as db:
        removed = db.execute(delete(ObjectOwnership).where(
            ObjectOwnership.object_id == image_id, ObjectOwnership.kind == "image", ObjectOwnership.owner == owner,
        ))
        if removed.rowcount != 1:
            raise HTTPException(status_code=404, detail="图片不存在")
        db.execute(delete(ImageGrant).where(ImageGrant.image_id == image_id))
        db.execute(delete(VisionConsent).where(VisionConsent.image_id == image_id))
        get_vision_service().delete_files(image_id)
        receipt = secrets.token_hex(12)
        db.add(ImageDeletion(receipt=receipt))
        db.commit()
    return {"receipt": receipt}


@router.get("/images/{image_id}")
def image(image_id: str, request: Request, variant: str | None = None):
    if not owns_object(request_owner(request), "image", image_id):
        raise HTTPException(status_code=404, detail="图片不存在")
    try:
        path = get_vision_service().get_image_path(image_id, variant)
    except VisionError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})
