"""ETF screening routes."""

import asyncio
import json
import logging
import queue
import threading
import time

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.models import ScreenResponse, ETFScreenResult, ETPEResult, VIXRegime, MacroSummary, PEHistoryPoint
from app.config import get_etf_symbols
from app.screener.vix import get_vix_regime
from app.screener.macro import get_macro_summary
from app.screener.pe import screen_etf_pe
from app.screener.technicals import score_technicals
from app.screener.scoring import calculate_conviction
from app.services.yahoo import get_current_price, get_pe_history

router = APIRouter()
logger = logging.getLogger(__name__)


def _default_vix():
    return VIXRegime(value=0, regime="unknown", score=0)


def _default_macro():
    return MacroSummary(
        yield_curve={"name": "Yield Curve", "value": None, "trend": "unknown", "score": 0},
        fed_funds={"name": "Fed Funds Rate", "value": None, "trend": "unknown", "score": 0},
        cpi={"name": "CPI YoY", "value": None, "trend": "unknown", "score": 0},
        total_score=0,
    )


@router.get("/screen", response_model=ScreenResponse)
def screen_etfs():
    """Screen all ETFs through the full pipeline (slow — fetches P/E + technicals)."""
    try:
        vix = get_vix_regime()
    except Exception as e:
        logger.warning(f"Failed to fetch VIX: {e}")
        vix = None

    try:
        macro = get_macro_summary()
    except Exception as e:
        logger.warning(f"Failed to fetch macro: {e}")
        macro = None

    etf_list = get_etf_symbols()
    results = []

    for i, etf in enumerate(etf_list):
        symbol = etf["symbol"]
        name = etf["name"]
        etf_type = etf["type"]
        description = etf.get("description")
        logger.info(f"Screening {i+1}/{len(etf_list)}: {symbol}")

        # Pause between ETFs to avoid Yahoo rate limits
        if i > 0:
            time.sleep(1.0)

        try:
            pe_result = screen_etf_pe(symbol, name, etf_type)
        except Exception as e:
            logger.warning(f"Failed to screen P/E for {symbol}: {e}")
            pe_result = ETPEResult(
                symbol=symbol, name=name, type=etf_type,
                current_pe=None, pe_percentile=None, forward_pe=None, price=None,
            )

        try:
            technicals = score_technicals(symbol)
        except Exception as e:
            logger.warning(f"Failed to compute technicals for {symbol}: {e}")
            technicals = None

        conviction = calculate_conviction(vix=vix, macro=macro, pe=pe_result, technicals=technicals)

        vix_for_result = vix if vix else _default_vix()

        result = ETFScreenResult(
            symbol=symbol, name=name, type=etf_type, description=description,
            vix_regime=vix_for_result,
            macro_score=macro.total_score if macro else 0,
            pe_result=pe_result, technicals=technicals,
            conviction_score=conviction, price=pe_result.price,
        )
        results.append(result)

    results.sort(key=lambda r: r.conviction_score, reverse=True)

    return ScreenResponse(
        results=results,
        vix=vix if vix else _default_vix(),
        macro=macro if macro else _default_macro(),
    )


@router.get("/screen/fast", response_model=ScreenResponse)
def screen_etfs_fast():
    """Fast screen — prices only, skip P/E and technicals."""
    try:
        vix = get_vix_regime()
    except Exception as e:
        logger.warning(f"Failed to fetch VIX: {e}")
        vix = None

    try:
        macro = get_macro_summary()
    except Exception as e:
        logger.warning(f"Failed to fetch macro: {e}")
        macro = None

    etf_list = get_etf_symbols()
    results = []

    vix_for_result = vix if vix else _default_vix()

    for i, etf in enumerate(etf_list):
        symbol = etf["symbol"]
        name = etf["name"]
        etf_type = etf["type"]
        description = etf.get("description")
        logger.info(f"Fast screening {i+1}/{len(etf_list)}: {symbol}")

        try:
            price = get_current_price(symbol)
        except Exception as e:
            logger.warning(f"Failed to get price for {symbol}: {e}")
            price = None

        pe_result = ETPEResult(
            symbol=symbol, name=name, type=etf_type,
            current_pe=None, pe_percentile=None, forward_pe=None, price=price,
        )

        conviction = calculate_conviction(vix=vix, macro=macro, pe=pe_result, technicals=None)

        result = ETFScreenResult(
            symbol=symbol, name=name, type=etf_type, description=description,
            vix_regime=vix_for_result,
            macro_score=macro.total_score if macro else 0,
            pe_result=pe_result, technicals=None,
            conviction_score=conviction, price=price,
        )
        results.append(result)

    results.sort(key=lambda r: r.conviction_score, reverse=True)

    return ScreenResponse(
        results=results,
        vix=vix if vix else _default_vix(),
        macro=macro if macro else _default_macro(),
    )


@router.get("/screen/fast/stream")
async def screen_etfs_fast_stream(request: Request):
    """SSE streaming version of fast screen — results delivered incrementally."""
    q: queue.Queue = queue.Queue()
    etf_list = get_etf_symbols()

    def worker():
        try:
            vix = get_vix_regime()
        except Exception as e:
            logger.warning(f"Failed to fetch VIX: {e}")
            vix = None
        q.put(("vix", vix.model_dump() if vix else None))

        try:
            macro = get_macro_summary()
        except Exception as e:
            logger.warning(f"Failed to fetch macro: {e}")
            macro = None
        q.put(("macro", macro.model_dump() if macro else None))

        vix_obj = vix if vix else _default_vix()
        macro_obj = macro if macro else _default_macro()

        for i, etf in enumerate(etf_list):
            symbol = etf["symbol"]
            name = etf["name"]
            etf_type = etf["type"]
            description = etf.get("description")
            logger.info(f"Fast streaming {i+1}/{len(etf_list)}: {symbol}")

            try:
                price = get_current_price(symbol)
            except Exception as e:
                logger.warning(f"Failed to get price for {symbol}: {e}")
                price = None

            pe_result = ETPEResult(
                symbol=symbol, name=name, type=etf_type,
                current_pe=None, pe_percentile=None, forward_pe=None, price=price,
            )
            conviction = calculate_conviction(vix=vix, macro=macro, pe=pe_result, technicals=None)

            result = ETFScreenResult(
                symbol=symbol, name=name, type=etf_type, description=description,
                vix_regime=vix_obj,
                macro_score=macro_obj.total_score,
                pe_result=pe_result, technicals=None,
                conviction_score=conviction, price=price,
            )
            q.put(("result", result.model_dump()))

        q.put(("complete", {"total": len(etf_list)}))

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

    async def event_stream():
        while True:
            if await request.is_disconnected():
                break
            try:
                msg_type, data = await asyncio.to_thread(q.get, True, 2.0)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue

            if msg_type == "complete":
                yield f"data: {json.dumps({'type': 'complete', 'data': data})}\n\n"
                break
            else:
                yield f"data: {json.dumps({'type': msg_type, 'data': data})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/screen/stream")
async def screen_etfs_stream(request: Request):
    """SSE streaming version of full screen — results delivered incrementally."""
    q: queue.Queue = queue.Queue()
    etf_list = get_etf_symbols()

    def worker():
        try:
            vix = get_vix_regime()
        except Exception as e:
            logger.warning(f"Failed to fetch VIX: {e}")
            vix = None
        q.put(("vix", vix.model_dump() if vix else None))

        try:
            macro = get_macro_summary()
        except Exception as e:
            logger.warning(f"Failed to fetch macro: {e}")
            macro = None
        q.put(("macro", macro.model_dump() if macro else None))

        vix_obj = vix if vix else _default_vix()
        macro_obj = macro if macro else _default_macro()

        for i, etf in enumerate(etf_list):
            symbol = etf["symbol"]
            name = etf["name"]
            etf_type = etf["type"]
            description = etf.get("description")
            logger.info(f"Full streaming {i+1}/{len(etf_list)}: {symbol}")

            if i > 0:
                time.sleep(1.0)

            try:
                pe_result = screen_etf_pe(symbol, name, etf_type)
            except Exception as e:
                logger.warning(f"Failed to screen P/E for {symbol}: {e}")
                pe_result = ETPEResult(
                    symbol=symbol, name=name, type=etf_type,
                    current_pe=None, pe_percentile=None, forward_pe=None, price=None,
                )

            try:
                technicals = score_technicals(symbol)
            except Exception as e:
                logger.warning(f"Failed to compute technicals for {symbol}: {e}")
                technicals = None

            conviction = calculate_conviction(vix=vix, macro=macro, pe=pe_result, technicals=technicals)

            result = ETFScreenResult(
                symbol=symbol, name=name, type=etf_type, description=description,
                vix_regime=vix_obj,
                macro_score=macro_obj.total_score,
                pe_result=pe_result, technicals=technicals,
                conviction_score=conviction, price=pe_result.price,
            )
            q.put(("result", result.model_dump()))

        q.put(("complete", {"total": len(etf_list)}))

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

    async def event_stream():
        while True:
            if await request.is_disconnected():
                break
            try:
                msg_type, data = await asyncio.to_thread(q.get, True, 2.0)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue

            if msg_type == "complete":
                yield f"data: {json.dumps({'type': 'complete', 'data': data})}\n\n"
                break
            else:
                yield f"data: {json.dumps({'type': msg_type, 'data': data})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/pe-history/{symbol}", response_model=list[PEHistoryPoint])
def get_etf_pe_history(symbol: str):
    """Get historical PE (price percentile) data for an ETF or stock."""
    data = get_pe_history(symbol)
    return [PEHistoryPoint(**p) for p in data]