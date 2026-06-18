"""Background job scheduler for pre-fetching and caching stock data.

Runs periodic jobs to populate the cache with price history, P/E data,
and earnings data so that API endpoints return instantly from cache.
"""

import logging
import threading
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler

from app.cache import cache
from app.config import get_etf_symbols, get_stock_symbols
from app.screener.vix import get_vix_regime
from app.screener.macro import get_macro_summary
from app.services.yahoo import get_current_price, get_pe_ratio

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None
_paused: bool = False

# ── Live progress tracking ──────────────────────────────────────────────────

_job_status: dict = {
    "scheduler_state": "stopped",  # stopped | running | paused
    "running": False,
    "current_phase": None,         # e.g. "prices", "pe", "eps"
    "current_symbol": None,         # e.g. "AAPL"
    "progress": None,              # e.g. "12/79"
    "last_vix_macro": None,
    "last_prices": None,
    "last_pe": None,
    "last_eps": None,
    "last_full_refresh": None,
    "error": None,
}


def get_job_status() -> dict:
    """Return current job status, including live progress."""
    status = {**_job_status, "cache_stats": cache.disk_stats()}
    if _scheduler and _scheduler.running:
        status["scheduled_jobs"] = [
            {"id": j.id, "next_run": str(j.next_run_time) if j.next_run_time else "paused"}
            for j in _scheduler.get_jobs()
        ]
    else:
        status["scheduled_jobs"] = []
    return status


# ── Job functions ────────────────────────────────────────────────────────────

def _all_symbols() -> list[str]:
    """Get deduplicated list of all configured symbols."""
    symbols = []
    for etf in get_etf_symbols():
        symbols.append(etf["symbol"])
    for stock in get_stock_symbols():
        symbols.append(stock["symbol"])
    return list(dict.fromkeys(symbols))


def _refresh_vix_and_macro():
    """Refresh VIX regime and macro data."""
    if _paused:
        return
    _job_status["current_phase"] = "vix_macro"
    _job_status["current_symbol"] = None
    _job_status["progress"] = None

    try:
        vix = get_vix_regime()
        logger.info(f"Job: VIX={vix.value} ({vix.regime})")
    except Exception as e:
        logger.warning(f"Job: VIX refresh failed: {e}")

    try:
        macro = get_macro_summary()
        logger.info(f"Job: macro score={macro.total_score}/15")
    except Exception as e:
        logger.warning(f"Job: macro refresh failed: {e}")

    _job_status["last_vix_macro"] = datetime.utcnow().isoformat()


def _refresh_prices():
    """Refresh current prices for all symbols."""
    if _paused:
        return
    symbols = _all_symbols()
    _job_status["current_phase"] = "prices"
    logger.info(f"Job: refreshing prices ({len(symbols)} symbols)...")

    ok = 0
    for i, symbol in enumerate(symbols, 1):
        _job_status["current_symbol"] = symbol
        _job_status["progress"] = f"{i}/{len(symbols)}"
        try:
            if get_current_price(symbol):
                ok += 1
        except Exception:
            pass

    _job_status["current_symbol"] = None
    _job_status["progress"] = None
    _job_status["last_prices"] = datetime.utcnow().isoformat()
    logger.info(f"Job: refreshed {ok}/{len(symbols)} prices")


def _refresh_pe_and_fundamentals():
    """Refresh P/E ratios via yfinance .info (rate-limited)."""
    if _paused:
        return

    import app.services.yahoo as ym
    ym._yf_info_rate_limited = False
    ym._yf_info_rate_limited_until = 0.0

    symbols = _all_symbols()
    _job_status["current_phase"] = "pe"
    logger.info(f"Job: refreshing P/E ({len(symbols)} symbols)...")

    ok = 0
    for i, symbol in enumerate(symbols, 1):
        _job_status["current_symbol"] = symbol
        _job_status["progress"] = f"{i}/{len(symbols)}"
        try:
            pe_data = get_pe_ratio(symbol)
            if pe_data.get("trailing_pe") is not None:
                ok += 1
        except Exception:
            pass

    _job_status["current_symbol"] = None
    _job_status["progress"] = None
    _job_status["last_pe"] = datetime.utcnow().isoformat()
    logger.info(f"Job: refreshed P/E for {ok}/{len(symbols)} symbols")


def _refresh_eps_and_percentiles():
    """Refresh quarterly EPS and recompute P/E percentiles."""
    if _paused:
        return
    _job_status["current_phase"] = "eps"
    _job_status["current_symbol"] = None
    _job_status["progress"] = None

    from app.services.pe_engine import compute_all_pe_percentiles
    compute_all_pe_percentiles()

    _job_status["last_eps"] = datetime.utcnow().isoformat()


def _full_refresh():
    """Run all refresh jobs sequentially."""
    logger.info("Job: starting full refresh cycle...")
    _job_status["running"] = True
    _job_status["error"] = None
    try:
        _refresh_vix_and_macro()
        _refresh_prices()
        _refresh_pe_and_fundamentals()
        _refresh_eps_and_percentiles()
        _job_status["last_full_refresh"] = datetime.utcnow().isoformat()
    except Exception as e:
        logger.error(f"Job: full refresh failed: {e}")
        _job_status["error"] = str(e)
    finally:
        _job_status["running"] = False
        _job_status["current_phase"] = None
        _job_status["current_symbol"] = None
        _job_status["progress"] = None
    logger.info("Job: full refresh cycle complete")


# ── Scheduler lifecycle ─────────────────────────────────────────────────────

def start_scheduler():
    """Start the background job scheduler."""
    global _scheduler, _paused
    if _scheduler is not None and _scheduler.running:
        logger.info("Scheduler already running")
        return

    _paused = False
    _scheduler = BackgroundScheduler(
        job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 300}
    )

    _scheduler.add_job(_refresh_vix_and_macro, "interval", minutes=15, id="vix_macro")
    _scheduler.add_job(_refresh_prices, "interval", minutes=15, id="prices")
    _scheduler.add_job(_refresh_pe_and_fundamentals, "interval", hours=6, id="pe_fundamentals")
    _scheduler.add_job(_refresh_eps_and_percentiles, "interval", hours=24, id="eps_percentiles")

    _scheduler.start()
    _job_status["scheduler_state"] = "running"
    logger.info("Background scheduler started")

    thread = threading.Thread(target=_full_refresh, daemon=True)
    thread.start()


def stop_scheduler():
    """Stop the scheduler completely."""
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        _job_status["scheduler_state"] = "stopped"
        logger.info("Background scheduler stopped")


def pause_scheduler():
    """Pause all scheduled jobs."""
    global _paused
    if _scheduler and _scheduler.running:
        _paused = True
        for job in _scheduler.get_jobs():
            job.pause()
        _job_status["scheduler_state"] = "paused"
        logger.info("Background scheduler paused")


def resume_scheduler():
    """Resume all paused jobs."""
    global _paused
    if _scheduler and _scheduler.running:
        _paused = False
        for job in _scheduler.get_jobs():
            job.resume()
        _job_status["scheduler_state"] = "running"
        logger.info("Background scheduler resumed")


def trigger_refresh():
    """Trigger a full refresh now."""
    if _job_status["running"]:
        logger.warning("Refresh already in progress, skipping")
        return False
    thread = threading.Thread(target=_full_refresh, daemon=True)
    thread.start()
    return True