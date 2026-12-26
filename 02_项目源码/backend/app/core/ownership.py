"""Anonymous browser ownership without exposing private records to other visitors."""
from __future__ import annotations

import hashlib
import re
import secrets
import time

from fastapi import Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .database import ImageGrant, ObjectOwnership, SessionLocal, VisionConsent

COOKIE_NAME = "housemind_visitor"
COOKIE_MAX_AGE = 7 * 24 * 60 * 60
COOKIE_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z")


def bind_request_owner(request: Request) -> str | None:
    token = request.cookies.get(COOKIE_NAME, "")
    new_token = None
    if not COOKIE_TOKEN.fullmatch(token):
        token = new_token = secrets.token_urlsafe(32)
    request.state.owner = hashlib.sha256(token.encode("ascii")).hexdigest()
    return new_token


def request_owner(request: Request) -> str:
    return request.state.owner


def owner_ids(owner: str, kind: str):
    return select(ObjectOwnership.object_id).where(
        ObjectOwnership.kind == kind,
        ObjectOwnership.owner == owner,
    )


def claim_object(
    db: Session, owner: str, kind: str, object_id: str, *, remote_consent: bool = False,
) -> None:
    db.add(ObjectOwnership(kind=kind, object_id=object_id, owner=owner, remote_consent=remote_consent))


def owns_object(owner: str, kind: str, object_id: str, *, db: Session | None = None) -> bool:
    def matches(session: Session) -> bool:
        row = session.get(ObjectOwnership, (kind, object_id))
        return row is not None and row.owner == owner

    if db is not None:
        return matches(db)
    with SessionLocal() as session:
        return matches(session)


def image_allows_remote(image_id: str, destination: str) -> bool:
    with SessionLocal() as db:
        row = db.get(ObjectOwnership, ("image", image_id))
        consent = db.get(VisionConsent, image_id)
        return bool(row and row.remote_consent and consent and consent.destination == destination)


GRANT_LIFETIME = 300


def _grant_digest(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def issue_image_grant(owner: str, image_id: str) -> str:
    with SessionLocal() as db:
        if not owns_object(owner, "image", image_id, db=db):
            raise ValueError("图片不可用")
        now = int(time.time())
        db.execute(delete(ImageGrant).where(ImageGrant.expires_at <= now))
        code = secrets.token_urlsafe(32)
        db.merge(ImageGrant(image_id=image_id, owner=owner, digest=_grant_digest(code),
                            expires_at=now + GRANT_LIFETIME))
        db.commit()
        return code


def consume_image_grant(image_id: str, code: str) -> str:
    # A single conditional write prevents two clients redeeming the same code.
    with SessionLocal() as db:
        row = db.get(ImageGrant, image_id)
        if not row or not owns_object(row.owner, "image", image_id, db=db):
            raise ValueError("请由上传者重新授权图片分析结果")
        owner = row.owner
        used = db.execute(delete(ImageGrant).where(
            ImageGrant.image_id == image_id, ImageGrant.owner == owner,
            ImageGrant.digest == _grant_digest(code), ImageGrant.expires_at > int(time.time()),
        ).execution_options(synchronize_session=False))
        if used.rowcount != 1:
            raise ValueError("请由上传者重新授权图片分析结果")
        db.commit()
        return owner
