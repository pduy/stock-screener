"""Macro data routes."""

from fastapi import APIRouter, HTTPException
import logging

from app.models import MacroSummary, VIXRegime
from app.screener.vix import get_vix_regime
from app.screener.macro import get_macro_summary

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/vix")
def get_vix():
    result = get_vix_regime()
    if result is None:
        return VIXRegime(value=0, regime="unknown", score=0)
    return result


@router.get("/summary")
def get_summary():
    try:
        return get_macro_summary()
    except Exception as e:
        logger.error(f"Failed to fetch macro summary: {e}")
        raise HTTPException(status_code=502, detail=f"Failed to fetch macro data: {e}")