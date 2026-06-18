"""FastAPI application for Stock Screener."""

import logging

logging.basicConfig(level=logging.INFO)

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes import macro, etfs, stocks
from app.cache import cache
from app.jobs import (
    start_scheduler, stop_scheduler, pause_scheduler,
    resume_scheduler, trigger_refresh, get_job_status,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: clean cache, start background jobs. Shutdown: stop jobs."""
    # Startup
    removed = cache.cleanup_expired()
    stats = cache.disk_stats()
    logging.info(f"Cache startup: cleaned {removed} expired entries, "
                 f"disk has {stats['disk_files']} files ({stats['disk_size_mb']} MB), "
                 f"memory has {stats['memory_keys']} keys")

    # Start background data refresh jobs
    try:
        start_scheduler()
        logging.info("Background job scheduler started")
    except Exception as e:
        logging.warning(f"Could not start background scheduler: {e}")

    yield

    # Shutdown
    try:
        stop_scheduler()
        logging.info("Background scheduler stopped")
    except Exception:
        pass


app = FastAPI(title="Stock Screener API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(macro.router, prefix="/api/macro", tags=["macro"])
app.include_router(etfs.router, prefix="/api/etfs", tags=["etfs"])
app.include_router(stocks.router, prefix="/api/stocks", tags=["stocks"])


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "cache": cache.disk_stats(),
    }


@app.get("/api/jobs/status")
def job_status():
    """Check background job status — shows scheduler state, last run times, next scheduled runs."""
    return get_job_status()


@app.post("/api/jobs/start")
def jobs_start():
    """Start the background scheduler (if stopped)."""
    try:
        start_scheduler()
        return {"status": "started", "scheduler_state": "running"}
    except Exception as e:
        return {"error": str(e)}


@app.post("/api/jobs/stop")
def jobs_stop():
    """Stop the background scheduler completely (no more scheduled runs)."""
    try:
        stop_scheduler()
        return {"status": "stopped", "scheduler_state": "stopped"}
    except Exception as e:
        return {"error": str(e)}


@app.post("/api/jobs/pause")
def jobs_pause():
    """Pause all scheduled jobs (they won't fire until resumed)."""
    try:
        pause_scheduler()
        return {"status": "paused", "scheduler_state": "paused"}
    except Exception as e:
        return {"error": str(e)}


@app.post("/api/jobs/resume")
def jobs_resume():
    """Resume all paused scheduled jobs."""
    try:
        resume_scheduler()
        return {"status": "resumed", "scheduler_state": "running"}
    except Exception as e:
        return {"error": str(e)}


@app.post("/api/jobs/refresh")
def jobs_refresh():
    """Trigger a full data refresh right now (runs in background thread)."""
    started = trigger_refresh()
    if started:
        return {"status": "refresh_started"}
    return {"status": "refresh_already_running"}


@app.post("/api/cache/cleanup")
def cache_cleanup():
    """Manual trigger for cache cleanup."""
    removed = cache.cleanup_expired()
    stats = cache.disk_stats()
    return {"removed": removed, "stats": stats}


@app.post("/api/cache/clear")
def cache_clear():
    """Clear all in-memory cache (keeps disk cache)."""
    cache.clear()
    return {"status": "cleared", "disk_stats": cache.disk_stats()}