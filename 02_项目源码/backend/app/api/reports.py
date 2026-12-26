"""Saved analyses for printable investment reports."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from ..core.database import SavedAnalysis, SessionLocal, init_db
from ..core.ownership import claim_object, owner_ids, owns_object, request_owner
from ..schemas.requests import ReportRequest
from .deps import enforce_rate

router = APIRouter(prefix="/reports", tags=["reports"])


@router.post("")
def save(payload: ReportRequest, request: Request) -> dict:
    enforce_rate(request, "reports", limit=20)
    init_db()
    db = SessionLocal()
    try:
        item = SavedAnalysis(
            id=str(uuid.uuid4()),
            kind=payload.kind,
            title=payload.title,
            payload=payload.payload,
        )
        db.add(item)
        claim_object(db, request_owner(request), "report", item.id)
        db.commit()
        return {"id": item.id, "created_at": item.created_at.isoformat()}
    finally:
        db.close()


@router.get("")
def list_reports(request: Request) -> dict:
    init_db()
    db = SessionLocal()
    try:
        rows = db.scalars(
            select(SavedAnalysis)
            .where(SavedAnalysis.id.in_(owner_ids(request_owner(request), "report")))
            .order_by(SavedAnalysis.created_at.desc())
            .limit(30)
        ).all()
        return {
            "items": [
                {"id": row.id, "kind": row.kind, "title": row.title, "created_at": row.created_at.isoformat()}
                for row in rows
            ]
        }
    finally:
        db.close()


@router.get("/{report_id}")
def get_report(report_id: str, request: Request) -> dict:
    db = SessionLocal()
    try:
        row = db.get(SavedAnalysis, report_id) if owns_object(request_owner(request), "report", report_id, db=db) else None
        if not row:
            raise HTTPException(status_code=404, detail="报告不存在")
        return {
            "id": row.id,
            "kind": row.kind,
            "title": row.title,
            "payload": row.payload,
            "created_at": row.created_at.isoformat(),
        }
    finally:
        db.close()
