"""Historical Beijing resale and rental evidence endpoints."""
from fastapi import APIRouter, HTTPException, Query

from ml.beijing import SOURCE

from ..schemas.requests import BeijingValuationRequest
from ..services.beijing_service import BeijingModelUnavailable, get_beijing_service

router = APIRouter(prefix="/beijing", tags=["beijing"])


@router.get("/meta")
def meta() -> dict:
    try:
        return get_beijing_service().meta()
    except BeijingModelUnavailable as exc:
        return {"available": False, "source": SOURCE, "detail": str(exc)}


@router.get("/communities")
def communities(district: str = Query(max_length=30), business: str = Query(max_length=40)) -> dict:
    try:
        return {"items": get_beijing_service().community_options(district, business)}
    except BeijingModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/analyze")
def analyze(payload: BeijingValuationRequest) -> dict:
    try:
        return get_beijing_service().analyze(payload)
    except BeijingModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/area-profile")
def area_profile(payload: BeijingValuationRequest) -> dict:
    try:
        return get_beijing_service().area_profile(payload)
    except BeijingModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
