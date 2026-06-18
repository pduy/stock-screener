"""Stock screening and detail routes."""

import asyncio
import json
import logging
import queue
import threading
import time

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.models import (
    StockDetail, Fundamentals, TechnicalSignals,
    StockScreenResult, StockScreenResponse, ETPEResult,
    VIXRegime, MacroSummary, PEHistoryPoint,
)
from app.config import get_stock_symbols
from app.services.yahoo import get_current_price, get_etf_info, get_pe_history
from app.screener.vix import get_vix_regime
from app.screener.macro import get_macro_summary
from app.screener.pe import screen_etf_pe
from app.screener.technicals import score_technicals
from app.screener.fundamentals import get_stock_fundamentals_scored
from app.screener.scoring import calculate_conviction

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


@router.get("/detail/{symbol}", response_model=StockDetail)
def get_stock_detail(symbol: str):
    """Get full fundamental + technical detail for a stock."""
    info = get_etf_info(symbol)
    fundamentals = get_stock_fundamentals_scored(symbol)
    technicals = score_technicals(symbol)

    return StockDetail(
        symbol=symbol,
        name=info.get("name", symbol),
        sector=info.get("sector"),
        description=info.get("description"),
        fundamentals=fundamentals,
        technicals=technicals,
    )


@router.get("/etf-holdings/{etf_symbol}", response_model=list[StockDetail])
def get_etf_holdings_detail(etf_symbol: str):
    """Get fundamental + technical details for top holdings of an ETF."""
    from app.services.yahoo import get_etf_holdings
    holdings = get_etf_holdings(etf_symbol)
    results = []

    # Limit to top 10 holdings for performance
    for symbol in holdings[:10]:
        info = get_etf_info(symbol)
        fundamentals = get_stock_fundamentals_scored(symbol)
        technicals = score_technicals(symbol)

        results.append(StockDetail(
            symbol=symbol,
            name=info.get("name", symbol),
            sector=info.get("sector"),
            description=info.get("description"),
            fundamentals=fundamentals,
            technicals=technicals,
        ))

    return results


@router.get("/screen", response_model=StockScreenResponse)
def screen_stocks():
    """Screen individual stocks through the full pipeline."""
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

    stock_list = get_stock_symbols()
    results = []

    for i, stock in enumerate(stock_list):
        symbol = stock["symbol"]
        name = stock["name"]
        sector = stock.get("sector")
        description = stock.get("description")
        logger.info(f"Screening stock {i+1}/{len(stock_list)}: {symbol}")

        # Pause between stocks to avoid Yahoo rate limits
        if i > 0:
            time.sleep(1.0)

        try:
            pe_result = screen_etf_pe(symbol, name, "stock")
        except Exception as e:
            logger.warning(f"Failed to screen P/E for {symbol}: {e}")
            pe_result = ETPEResult(
                symbol=symbol, name=name, type="stock",
                current_pe=None, pe_percentile=None, forward_pe=None, price=None,
            )

        try:
            fundamentals = get_stock_fundamentals_scored(symbol)
        except Exception as e:
            logger.warning(f"Failed to get fundamentals for {symbol}: {e}")
            fundamentals = None

        try:
            technicals = score_technicals(symbol)
        except Exception as e:
            logger.warning(f"Failed to compute technicals for {symbol}: {e}")
            technicals = None

        price = pe_result.price if pe_result else None
        fund_score = fundamentals.score if fundamentals else None

        conviction = calculate_conviction(
            vix=vix, macro=macro, pe=pe_result,
            technicals=technicals, fundamentals_score=fund_score,
        )

        result = StockScreenResult(
            symbol=symbol, name=name, sector=sector, description=description,
            price=price, pe_result=pe_result,
            fundamentals=fundamentals, technicals=technicals,
            conviction_score=conviction,
        )
        results.append(result)

    results.sort(key=lambda r: r.conviction_score, reverse=True)

    return StockScreenResponse(
        results=results,
        vix=vix if vix else _default_vix(),
        macro=macro if macro else _default_macro(),
    )


@router.get("/screen/stream")
async def screen_stocks_stream(request: Request):
    """SSE streaming version of stock screen — results delivered incrementally."""
    q: queue.Queue = queue.Queue()
    stock_list = get_stock_symbols()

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

        for i, stock in enumerate(stock_list):
            symbol = stock["symbol"]
            name = stock["name"]
            sector = stock.get("sector")
            description = stock.get("description")
            logger.info(f"Streaming stock {i+1}/{len(stock_list)}: {symbol}")

            if i > 0:
                time.sleep(1.0)

            try:
                pe_result = screen_etf_pe(symbol, name, "stock")
            except Exception as e:
                logger.warning(f"Failed to screen P/E for {symbol}: {e}")
                pe_result = ETPEResult(
                    symbol=symbol, name=name, type="stock",
                    current_pe=None, pe_percentile=None, forward_pe=None, price=None,
                )

            try:
                fundamentals = get_stock_fundamentals_scored(symbol)
            except Exception as e:
                logger.warning(f"Failed to get fundamentals for {symbol}: {e}")
                fundamentals = None

            try:
                technicals = score_technicals(symbol)
            except Exception as e:
                logger.warning(f"Failed to compute technicals for {symbol}: {e}")
                technicals = None

            price = pe_result.price if pe_result else None
            fund_score = fundamentals.score if fundamentals else None
            conviction = calculate_conviction(
                vix=vix, macro=macro, pe=pe_result,
                technicals=technicals, fundamentals_score=fund_score,
            )

            result = StockScreenResult(
                symbol=symbol, name=name, sector=sector, description=description,
                price=price, pe_result=pe_result,
                fundamentals=fundamentals, technicals=technicals,
                conviction_score=conviction,
            )
            q.put(("result", result.model_dump()))

        q.put(("complete", {"total": len(stock_list)}))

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
def get_stock_pe_history(symbol: str):
    """Get historical PE (price percentile) data for a stock."""
    data = get_pe_history(symbol)
    return [PEHistoryPoint(**p) for p in data]