"""Stock Screener CLI — command-line interface for screening and analysis."""

import sys
import os
import json
import time
import threading
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root
_env_path = Path(__file__).resolve().parent.parent.parent / ".env"
if _env_path.exists():
    load_dotenv(_env_path)

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.text import Text

# Ensure app modules can be imported
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent))

from app.config import get_etf_symbols, get_stock_symbols, get_known_pe, get_etf_holdings_config
from app.screener.vix import get_vix_regime
from app.screener.macro import get_macro_summary
from app.screener.pe import screen_etf_pe, score_pe_percentile
from app.screener.technicals import score_technicals
from app.screener.fundamentals import get_stock_fundamentals_scored
from app.screener.scoring import calculate_conviction
from app.services.yahoo import (
    get_current_price, get_pe_ratio, calculate_pe_percentile,
    estimate_etf_pe_from_holdings, get_pe_history, get_etf_info,
    get_stock_fundamentals as get_yahoo_fundamentals, get_earnings_surprises,
)
from app.cache import cache

console = Console()


# ── Helpers ──────────────────────────────────────────────────────────────────

def conviction_color(score: int) -> str:
    if score >= 70: return "green"
    if score >= 50: return "yellow"
    if score >= 30: return "orange3"
    return "dim"

def pe_percentile_color(pct: float | None) -> str:
    if pct is None: return "dim"
    if pct <= 25: return "green"
    if pct <= 50: return "yellow"
    if pct <= 75: return "orange3"
    return "red"

def regime_style(regime: str) -> str:
    return {"calm": "green", "elevated": "yellow", "high": "red", "extreme": "bold red"}.get(regime, "dim")


# ── CLI ───────────────────────────────────────────────────────────────────────

@click.group()
def cli():
    """📉 Stock Screener CLI — screen ETFs and stocks from the terminal."""
    pass


# ── ETF Screen ───────────────────────────────────────────────────────────────

@cli.command("etfs")
@click.option("--mode", type=click.Choice(["fast", "full"]), default="fast", help="Screen mode")
@click.option("--top", default=10, help="Show top N results")
@click.option("--sort", "sort_by", type=click.Choice(["conviction", "pe", "price"]), default="conviction", help="Sort column")
def screen_etfs(mode, top, sort_by):
    """Screen ETFs through the VIX → Macro → P/E → Technicals pipeline."""
    with console.status("[bold green]Fetching VIX and macro data...") as status:
        try:
            vix = get_vix_regime()
        except Exception as e:
            console.print(f"[red]VIX fetch failed: {e}[/red]")
            vix = None
        try:
            macro = get_macro_summary()
        except Exception as e:
            console.print(f"[red]Macro fetch failed: {e}[/red]")
            macro = None

    if vix:
        console.print(Panel(
            f"VIX: [{regime_style(vix.regime)}]{vix.value:.1f} — {vix.regime.upper()}[/{regime_style(vix.regime)}]  •  Score: {vix.score}/30",
            title="VIX Regime", border_style="blue"
        ))

    if macro:
        table = Table(title="Macro Signals", show_header=False, border_style="dim")
        table.add_column("Signal", style="cyan")
        table.add_column("Value")
        table.add_column("Trend")
        table.add_column("Score", justify="right")
        for sig in [macro.yield_curve, macro.fed_funds, macro.cpi]:
            trend_icon = {"favorable": "🟢", "neutral": "🟡", "unfavorable": "🔴"}.get(sig.trend, "⚪")
            table.add_row(sig.name, str(sig.value) if sig.value else "N/A", f"{trend_icon} {sig.trend}", str(sig.score))
        table.add_row("", "", "[bold]Total[/bold]", f"[bold]{macro.total_score}/15[/bold]")
        console.print(table)

    etf_list = get_etf_symbols()
    vix_obj = vix if vix else __import__("app.models", fromlist=["VIXRegime"]).VIXRegime(value=0, regime="unknown", score=0)
    macro_obj = macro if macro else __import__("app.models", fromlist=["MacroSummary"]).MacroSummary(
        yield_curve={"name": "Yield Curve", "value": None, "trend": "unknown", "score": 0},
        fed_funds={"name": "Fed Funds Rate", "value": None, "trend": "unknown", "score": 0},
        cpi={"name": "CPI YoY", "value": None, "trend": "unknown", "score": 0},
        total_score=0,
    )

    results = []
    with Progress(
        SpinnerColumn(), TextColumn("[progress.description]{task.description}"),
        BarColumn(), TaskProgressColumn(), console=console,
    ) as progress:
        task = progress.add_task("Screening ETFs...", total=len(etf_list))
        for i, etf in enumerate(etf_list):
            symbol = etf["symbol"]
            name = etf["name"]
            etf_type = etf["type"]
            progress.update(task, description=f"Screening {symbol} ({i+1}/{len(etf_list)})")

            if mode == "full" and i > 0:
                time.sleep(1.0)

            try:
                pe_result = screen_etf_pe(symbol, name, etf_type)
            except Exception as e:
                console.print(f"[dim]P/E failed for {symbol}: {e}[/dim]")
                pe_result = __import__("app.models", fromlist=["ETPEResult"]).ETPEResult(
                    symbol=symbol, name=name, type=etf_type,
                    current_pe=None, pe_percentile=None, forward_pe=None, price=None,
                )

            technicals = None
            if mode == "full":
                try:
                    technicals = score_technicals(symbol)
                except Exception:
                    pass

            conviction = calculate_conviction(vix=vix, macro=macro, pe=pe_result, technicals=technicals)

            results.append({
                "symbol": symbol, "name": name, "type": etf_type,
                "conviction": conviction,
                "price": pe_result.price,
                "pe": pe_result.current_pe,
                "pe_pct": pe_result.pe_percentile,
                "pe_est": pe_result.pe_estimated,
                "rsi": technicals.rsi if technicals else None,
                "below_200sma": technicals.below_200sma if technicals else None,
                "vol_spike": technicals.volume_spike if technicals else None,
            })
            progress.advance(task)

    # Sort
    if sort_by == "conviction":
        results.sort(key=lambda x: x["conviction"], reverse=True)
    elif sort_by == "pe":
        results.sort(key=lambda x: x["pe"] if x["pe"] else 999, reverse=False)
    elif sort_by == "price":
        results.sort(key=lambda x: x["price"] if x["price"] else 0, reverse=True)

    # Display
    table = Table(title=f"ETF Screen ({mode}, top {top})", show_lines=True)
    table.add_column("Symbol", style="bold cyan")
    table.add_column("Name", max_width=20)
    table.add_column("Type", max_width=8)
    table.add_column("Conviction", justify="right")
    table.add_column("Price", justify="right")
    table.add_column("P/E", justify="right")
    table.add_column("Val%", justify="right")
    table.add_column("RSI", justify="right")

    for r in results[:top]:
        pe_str = f'{r["pe"]:.1f}' if r["pe"] else "—"
        if r["pe_est"]:
            pe_str += " [dim]est[/dim]"
        pct_str = f'{r["pe_pct"]:.0f}%' if r["pe_pct"] is not None else "—"

        table.add_row(
            r["symbol"],
            r["name"],
            r["type"],
            f"[{conviction_color(r['conviction'])}]{r['conviction']}[/{conviction_color(r['conviction'])}]",
            f'{r["price"]:.2f}' if r["price"] else "—",
            pe_str,
            f"[{pe_percentile_color(r['pe_pct'])}]{pct_str}[/{pe_percentile_color(r['pe_pct'])}]",
            f'{r["rsi"]:.0f}' if r["rsi"] else "—",
        )
    console.print(table)


# ── Stock Screen ─────────────────────────────────────────────────────────────

@cli.command("stocks")
@click.option("--top", default=10, help="Show top N results")
@click.option("--sort", "sort_by", type=click.Choice(["conviction", "pe", "price"]), default="conviction")
def screen_stocks(top, sort_by):
    """Screen individual stocks through the full pipeline."""
    with console.status("[bold green]Fetching VIX and macro..."):
        try:
            vix = get_vix_regime()
        except Exception:
            vix = None
        try:
            macro = get_macro_summary()
        except Exception:
            macro = None

    if vix:
        console.print(f"VIX: [{regime_style(vix.regime)}]{vix.value:.1f}[/{regime_style(vix.regime)}] ({vix.regime})  Score: {vix.score}/30")

    stock_list = get_stock_symbols()
    vix_obj = vix if vix else __import__("app.models", fromlist=["VIXRegime"]).VIXRegime(value=0, regime="unknown", score=0)
    macro_obj = macro if macro else __import__("app.models", fromlist=["MacroSummary"]).MacroSummary(
        yield_curve={"name": "Yield Curve", "value": None, "trend": "unknown", "score": 0},
        fed_funds={"name": "Fed Funds Rate", "value": None, "trend": "unknown", "score": 0},
        cpi={"name": "CPI YoY", "value": None, "trend": "unknown", "score": 0},
        total_score=0,
    )

    results = []
    with Progress(
        SpinnerColumn(), TextColumn("{task.description}"),
        BarColumn(), TaskProgressColumn(), console=console,
    ) as progress:
        task = progress.add_task("Screening stocks...", total=len(stock_list))
        for i, stock in enumerate(stock_list):
            symbol = stock["symbol"]
            name = stock["name"]
            progress.update(task, description=f"Screening {symbol} ({i+1}/{len(stock_list)})")

            if i > 0:
                time.sleep(1.0)

            try:
                pe_result = screen_etf_pe(symbol, name, "stock")
            except Exception as e:
                console.print(f"[dim]P/E failed for {symbol}: {e}[/dim]")
                pe_result = __import__("app.models", fromlist=["ETPEResult"]).ETPEResult(
                    symbol=symbol, name=name, type="stock",
                    current_pe=None, pe_percentile=None, forward_pe=None, price=None,
                )

            try:
                fundamentals = get_stock_fundamentals_scored(symbol)
            except Exception:
                fundamentals = None

            try:
                technicals = score_technicals(symbol)
            except Exception:
                technicals = None

            price = pe_result.price
            fund_score = fundamentals.score if fundamentals else None
            conviction = calculate_conviction(vix=vix, macro=macro, pe=pe_result, technicals=technicals, fundamentals_score=fund_score)

            results.append({
                "symbol": symbol, "name": name, "sector": stock.get("sector"),
                "conviction": conviction, "price": price,
                "pe": pe_result.current_pe, "pe_pct": pe_result.pe_percentile, "pe_est": pe_result.pe_estimated,
                "rsi": technicals.rsi if technicals else None,
                "de": fundamentals.debt_equity if fundamentals else None,
                "fcf": fundamentals.fcf_positive if fundamentals else None,
                "margin": fundamentals.profit_margin if fundamentals else None,
            })
            progress.advance(task)

    if sort_by == "conviction":
        results.sort(key=lambda x: x["conviction"], reverse=True)
    elif sort_by == "pe":
        results.sort(key=lambda x: x["pe"] if x["pe"] else 999)
    elif sort_by == "price":
        results.sort(key=lambda x: x["price"] if x["price"] else 0, reverse=True)

    table = Table(title=f"Stock Screen (top {top})", show_lines=True)
    table.add_column("Symbol", style="bold cyan")
    table.add_column("Name", max_width=16)
    table.add_column("Sector", max_width=10)
    table.add_column("Conv", justify="right")
    table.add_column("Price", justify="right")
    table.add_column("P/E", justify="right")
    table.add_column("Val%", justify="right")
    table.add_column("D/E", justify="right")
    table.add_column("FCF+", justify="center")
    table.add_column("Margin", justify="right")

    for r in results[:top]:
        pe_str = f'{r["pe"]:.1f}' if r["pe"] else "—"
        if r["pe_est"]:
            pe_str += " [dim]est[/dim]"
        pct_str = f'{r["pe_pct"]:.0f}%' if r["pe_pct"] is not None else "—"
        de_str = f'{r["de"]:.2f}' if r["de"] is not None else "—"
        fcf_str = "✅" if r["fcf"] else ("❌" if r["fcf"] is False else "—")
        margin_str = f'{r["margin"]*100:.1f}%' if r["margin"] is not None else "—"

        table.add_row(
            r["symbol"], r["name"], r["sector"] or "—",
            f"[{conviction_color(r['conviction'])}]{r['conviction']}[/{conviction_color(r['conviction'])}]",
            f'{r["price"]:.2f}' if r["price"] else "—",
            pe_str,
            f"[{pe_percentile_color(r['pe_pct'])}]{pct_str}[/{pe_percentile_color(r['pe_pct'])}]",
            de_str, fcf_str, margin_str,
        )
    console.print(table)


# ── Symbol Info ───────────────────────────────────────────────────────────────

@cli.command("info")
@click.argument("symbol")
def symbol_info(symbol):
    """Show detailed info for a stock or ETF symbol."""
    symbol = symbol.upper()

    with console.status(f"Fetching info for {symbol}..."):
        info = get_etf_info(symbol)
        pe_data = get_pe_ratio(symbol)
        price = get_current_price(symbol)

    # P/E estimation
    pe = pe_data.get("trailing_pe")
    forward_pe = pe_data.get("forward_pe")
    pe_source = pe_data.get("pe_source", "unknown")
    pe_estimated = False

    if pe is None:
        pe, pe_estimated = estimate_etf_pe_from_holdings(symbol)
        if pe is not None:
            pe_source = "holdings_est"

    # P/E percentile
    pe_pct = None
    if pe is not None and pe > 0:
        pe_pct = calculate_pe_percentile(symbol, current_pe=pe)

    # Technicals
    with console.status("Computing technicals..."):
        technicals = score_technicals(symbol)

    # Fundamentals (for individual stocks)
    fundamentals = None
    with console.status("Fetching fundamentals..."):
        try:
            fundamentals = get_stock_fundamentals_scored(symbol)
        except Exception:
            pass

    # Display
    console.print(Panel(f"[bold]{symbol}[/bold] — {info.get('name', symbol)}", border_style="cyan"))

    # P/E Section
    pe_table = Table(title="Valuation", show_header=False, border_style="dim")
    pe_table.add_column("Metric", style="cyan")
    pe_table.add_column("Value")
    pe_pct_str = f"{pe_pct:.1f}%" if pe_pct is not None else "N/A"
    pe_source_label = {"live": "🟢 Live", "static": "🟡 Static", "holdings_est": "🔵 Est. from holdings"}.get(pe_source, pe_source)
    pe_row = f"{pe:.1f}" if pe else "N/A"
    if pe_estimated:
        pe_row += " [dim](estimated)[/dim]"

    pe_table.add_row("Price", f"${price:.2f}" if price else "N/A")
    pe_table.add_row("Trailing P/E", f"{pe_row}  [{pe_source_label}]")
    pe_table.add_row("Forward P/E", f"{forward_pe:.1f}" if forward_pe else "N/A")
    pe_table.add_row("P/E Percentile", f"[{pe_percentile_color(pe_pct)}]{pe_pct_str}[/{pe_percentile_color(pe_pct)}]  (0%=cheapest, 100%=most expensive)")
    console.print(pe_table)

    # Technicals
    if technicals:
        tech_table = Table(title="Technicals", show_header=False, border_style="dim")
        tech_table.add_column("Signal", style="cyan")
        tech_table.add_column("Value")
        tech_table.add_row("RSI (14)", f"{technicals.rsi:.1f}" if technicals.rsi else "N/A")
        tech_table.add_row("RSI Oversold", "✅ Yes" if technicals.rsi_oversold else "No")
        tech_table.add_row("Below 200 SMA", "✅ Yes" if technicals.below_200sma else "No")
        tech_table.add_row("Volume Spike", "⚡ Yes" if technicals.volume_spike else "No")
        tech_table.add_row("Tech Score", f"{technicals.score}/15")
        console.print(tech_table)

    # Fundamentals
    if fundamentals:
        fund_table = Table(title="Fundamentals", show_header=False, border_style="dim")
        fund_table.add_column("Metric", style="cyan")
        fund_table.add_column("Value")
        fund_table.add_row("Debt/Equity", f"{fundamentals.debt_equity:.2f}" if fundamentals.debt_equity is not None else "N/A")
        fund_table.add_row("FCF Positive", "✅ Yes" if fundamentals.fcf_positive else ("❌ No" if fundamentals.fcf_positive is False else "N/A"))
        fund_table.add_row("Profit Margin", f"{fundamentals.profit_margin*100:.1f}%" if fundamentals.profit_margin is not None else "N/A")
        fund_table.add_row("Earnings Surprise", ", ".join(f"{'+' if s>0 else ''}{s:.1f}%" for s in fundamentals.earnings_surprise) if fundamentals.earnings_surprise else "N/A")
        fund_table.add_row("Fund. Score", f"{fundamentals.score}/15")
        console.print(fund_table)

    # Description
    desc = info.get("description")
    if desc:
        console.print(Panel(desc, title="Description", border_style="dim"))


# ── P/E History ───────────────────────────────────────────────────────────────

@cli.command("pe-history")
@click.argument("symbol")
@click.option("--period", default="5y", help="Lookback period (1y, 2y, 5y)")
@click.option("--limit", default=20, help="Show last N data points")
def pe_history(symbol, period, limit):
    """Show historical P/E percentile data for a symbol."""
    symbol = symbol.upper()

    with console.status(f"Fetching P/E history for {symbol}..."):
        data = get_pe_history(symbol, period=period)

    if not data:
        console.print(f"[red]No P/E history data available for {symbol}[/red]")
        return

    pe_data = get_pe_ratio(symbol)
    current_pe = pe_data.get("trailing_pe")
    pe_estimated = False
    if current_pe is None:
        current_pe, pe_estimated = estimate_etf_pe_from_holdings(symbol)

    data_source = data[0].get("data_source", "pe") if data else "pe"
    source_label = "P/E-based" if data_source == "pe" else "⚠️ Price-based (P/E unavailable)"

    console.print(Panel(
        f"[bold]{symbol}[/bold]  •  Current P/E: {current_pe:.1f if current_pe else 'N/A'}{' [dim](est.)[/dim]' if pe_estimated else ''}  •  Data: {source_label}",
        border_style="cyan"
    ))

    # Show the last N points
    table = Table(title=f"P/E History (last {min(limit, len(data))} of {len(data)} points)", show_lines=True)
    table.add_column("Date", style="dim")
    table.add_column("Price", justify="right")
    if any(d.get("pe") for d in data):
        table.add_column("P/E", justify="right")
    table.add_column("Val%", justify="right")
    table.add_column("Zone", justify="center")

    for d in data[-limit:]:
        pe = d.get("pe")
        pct = d["percentile"]
        pct_str = f"{pct:.1f}%"
        zone = "🟢 Cheap" if pct <= 25 else ("🟡 Fair" if pct <= 50 else ("🟠 Avg" if pct <= 75 else "🔴 Expensive"))

        row = [d["date"], f"${d['price']:.2f}"]
        if any(dd.get("pe") for dd in data):
            row.append(f"{pe:.1f}" if pe else "—")
        row.extend([f"[{pe_percentile_color(pct)}]{pct_str}[/{pe_percentile_color(pct)}]", zone])
        table.add_row(*row)
    console.print(table)


# ── Holdings ──────────────────────────────────────────────────────────────────

@cli.command("holdings")
@click.argument("symbol")
def etf_holdings(symbol):
    """Show estimated P/E from top holdings of an ETF."""
    symbol = symbol.upper()
    holdings_config = get_etf_holdings_config()

    if symbol not in holdings_config:
        console.print(f"[yellow]No holdings configured for {symbol}.[/yellow]")
        console.print(f"Available: {', '.join(holdings_config.keys())}")
        return

    holdings = holdings_config[symbol]
    if not holdings:
        console.print(f"[yellow]{symbol} has no holdings data (bond/commodity ETF — P/E doesn't apply).[/yellow]")
        return

    table = Table(title=f"{symbol} Top Holdings (P/E Estimation)", show_lines=True)
    table.add_column("Symbol", style="bold cyan")
    table.add_column("Weight", justify="right")
    table.add_column("P/E", justify="right")
    table.add_column("Source", style="dim")

    cum_weight = 0
    weighted_pe = 0
    total_weight_used = 0
    holdings_used = 0

    for h in holdings:
        cum_weight += h["weight"]
        if cum_weight > 80:
            break

        pe_data = get_pe_ratio(h["symbol"])
        pe = pe_data.get("trailing_pe")
        source = pe_data.get("pe_source", "unknown")
        source_label = {"live": "🟢 Live", "static": "🟡 Static", "unknown": "⚪ Unknown"}.get(source, source)

        if pe is not None and pe > 0:
            weighted_pe += pe * h["weight"]
            total_weight_used += h["weight"]
            holdings_used += 1
            table.add_row(h["symbol"], f"{h['weight']:.1f}%", f"{pe:.1f}", source_label)
        else:
            table.add_row(h["symbol"], f"{h['weight']:.1f}%", "—", "[dim]N/A[/dim]")

    if total_weight_used > 0:
        estimated_pe = weighted_pe / total_weight_used
        console.print(table)
        console.print(Panel(
            f"[bold]Estimated P/E: {estimated_pe:.1f}[/bold]  (from {holdings_used}/{len(holdings)} holdings, {total_weight_used:.1f}% weight)",
            border_style="green"
        ))
    else:
        console.print(table)
        console.print("[yellow]Not enough P/E data available for estimation[/yellow]")


# ── Cache ────────────────────────────────────────────────────────────────────

@cli.group()
def cache_grp():
    """Cache management commands."""
    pass

cli.add_command(cache_grp, name="cache")

@cache_grp.command("stats")
def cache_stats():
    """Show cache statistics."""
    stats = cache.disk_stats()
    console.print(Panel(
        f"Disk files: [bold]{stats['disk_files']}[/bold]\n"
        f"Disk size: [bold]{stats['disk_size_mb']} MB[/bold]\n"
        f"Memory keys: [bold]{stats['memory_keys']}[/bold]",
        title="Cache Statistics", border_style="blue"
    ))

@cache_grp.command("cleanup")
def cache_cleanup():
    """Remove expired cache entries."""
    removed = cache.cleanup_expired()
    stats = cache.disk_stats()
    console.print(f"[green]Removed {removed} expired entries[/green]")
    console.print(f"Remaining: {stats['disk_files']} files, {stats['disk_size_mb']} MB")

@cache_grp.command("clear")
def cache_clear():
    """Clear in-memory cache (keeps disk cache)."""
    cache.clear()
    console.print("[yellow]In-memory cache cleared. Disk cache preserved.[/yellow]")

@cache_grp.command("nuke")
def cache_nuke():
    """Delete all cache files (memory + disk)."""
    import shutil
    from app.cache import CACHE_DIR
    if CACHE_DIR.exists():
        count = len(list(CACHE_DIR.glob("*.json")))
        shutil.rmtree(CACHE_DIR)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        console.print(f"[red]Deleted {count} cache files[/red]")
    else:
        console.print("[dim]No cache directory found[/dim]")


# ── Known P/E ──────────────────────────────────────────────────────────────────

@cli.command("known-pe")
def list_known_pe():
    """List all statically-known P/E values used as fallbacks."""
    known = get_known_pe()
    if not known:
        console.print("[yellow]No known P/E values configured[/yellow]")
        return

    table = Table(title=f"Known P/E Values ({len(known)} symbols)", show_lines=True)
    table.add_column("Symbol", style="bold cyan")
    table.add_column("P/E", justify="right")

    for sym, pe in sorted(known.items(), key=lambda x: x[0]):
        table.add_row(sym, f"{pe:.1f}")
    console.print(table)


# ── Jobs Management ────────────────────────────────────────────────────────────

@cli.group()
def jobs():
    """Manage background data refresh jobs."""
    pass


@jobs.command("status")
def jobs_status():
    """Show current job scheduler status, progress, and last run times."""
    from dotenv import load_dotenv
    from pathlib import Path
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    if env_path.exists():
        load_dotenv(env_path)

    import httpx
    base = os.environ.get("API_BASE_URL", "http://localhost:8000")

    try:
        r = httpx.get(f"{base}/api/jobs/status", timeout=5)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        console.print(f"[red]Cannot reach API at {base}: {e}[/red]")
        console.print("Is the backend running? (uvicorn app.main:app --port 8000)")
        return

    state = data.get("scheduler_state", "unknown")
    state_color = {"running": "green", "paused": "yellow", "stopped": "red"}.get(state, "dim")

    # Build lines
    lines = [f"Scheduler: [{state_color}]{state.upper()}[/{state_color}]"]

    if data.get("running"):
        lines.append("Refresh: [bold green]running[/bold green]")
        phase = data.get("current_phase")
        symbol = data.get("current_symbol")
        progress = data.get("progress")
        if phase:
            phase_label = {"vix_macro": "VIX & Macro", "prices": "Prices", "pe": "P/E & Fundamentals", "eps": "EPS & Percentiles"}.get(phase, phase)
            line = f"  Phase: [bold]{phase_label}[/bold]"
            if progress:
                line += f"  ({progress})"
            if symbol:
                line += f"  [dim]{symbol}[/dim]"
            lines.append(line)
    else:
        lines.append("Refresh: [dim]idle[/dim]")

    if data.get("error"):
        lines.append(f"[red]Last error: {data['error']}[/red]")

    lines.append(f"")
    lines.append(f"Last VIX/macro:  {data.get('last_vix_macro') or '[dim]never[/dim]'}")
    lines.append(f"Last prices:     {data.get('last_prices') or '[dim]never[/dim]'}")
    lines.append(f"Last P/E:        {data.get('last_pe') or '[dim]never[/dim]'}")
    lines.append(f"Last EPS/PE%:    {data.get('last_eps') or '[dim]never[/dim]'}")
    lines.append(f"Last full cycle: {data.get('last_full_refresh') or '[dim]never[/dim]'}")

    console.print(Panel("\n".join(lines), title="Job Scheduler", border_style="blue"))

    cache_stats = data.get("cache_stats", {})
    if cache_stats:
        console.print(f"  Cache: {cache_stats.get('memory_keys', 0)} in-memory, "
                     f"{cache_stats.get('disk_files', 0)} on disk ({cache_stats.get('disk_size_mb', 0)} MB)")

    scheduled = data.get("scheduled_jobs", [])
    if scheduled:
        console.print("\n  [bold]Scheduled jobs:[/bold]")
        for job in scheduled:
            next_run = job.get('next_run', 'unknown')
            if next_run == 'paused':
                next_run = '[yellow]paused[/yellow]'
            console.print(f"    {job['id']:<20} next: {next_run}")


@jobs.command("start")
def jobs_start():
    """Start the background scheduler (if stopped)."""
    import httpx
    base = os.environ.get("API_BASE_URL", "http://localhost:8000")
    try:
        r = httpx.post(f"{base}/api/jobs/start", timeout=5)
        r.raise_for_status()
        data = r.json()
        console.print(f"[green]Scheduler {data.get('scheduler_state', 'started')}[/green]")
    except Exception as e:
        console.print(f"[red]Failed: {e}[/red]")


@jobs.command("stop")
def jobs_stop():
    """Stop the background scheduler completely."""
    import httpx
    base = os.environ.get("API_BASE_URL", "http://localhost:8000")
    try:
        r = httpx.post(f"{base}/api/jobs/stop", timeout=5)
        r.raise_for_status()
        data = r.json()
        console.print(f"[yellow]Scheduler {data.get('scheduler_state', 'stopped')}[/yellow]")
    except Exception as e:
        console.print(f"[red]Failed: {e}[/red]")


@jobs.command("pause")
def jobs_pause():
    """Pause all scheduled jobs (keep scheduler running, but skip all jobs)."""
    import httpx
    base = os.environ.get("API_BASE_URL", "http://localhost:8000")
    try:
        r = httpx.post(f"{base}/api/jobs/pause", timeout=5)
        r.raise_for_status()
        data = r.json()
        console.print(f"[yellow]Scheduler {data.get('scheduler_state', 'paused')}[/yellow]")
        console.print("[dim]Scheduled jobs will not fire until you `jobs resume`[/dim]")
    except Exception as e:
        console.print(f"[red]Failed: {e}[/red]")


@jobs.command("resume")
def jobs_resume():
    """Resume a paused scheduler."""
    import httpx
    base = os.environ.get("API_BASE_URL", "http://localhost:8000")
    try:
        r = httpx.post(f"{base}/api/jobs/resume", timeout=5)
        r.raise_for_status()
        data = r.json()
        console.print(f"[green]Scheduler {data.get('scheduler_state', 'running')}[/green]")
        console.print("[dim]Scheduled jobs will fire at their normal intervals.[/dim]")
    except Exception as e:
        console.print(f"[red]Failed: {e}[/red]")


@jobs.command("refresh")
def jobs_refresh():
    """Trigger a full data refresh right now (runs in background)."""
    import httpx
    base = os.environ.get("API_BASE_URL", "http://localhost:8000")
    try:
        r = httpx.post(f"{base}/api/jobs/refresh", timeout=5)
        r.raise_for_status()
        data = r.json()
        if data.get("status") == "refresh_started":
            console.print("[green]Full data refresh started in background.[/green]")
            console.print("[dim]Use `stock-screener jobs status` to monitor progress.[/dim]")
        else:
            console.print(f"[yellow]{data.get('status', 'unknown')}[/yellow]")
    except Exception as e:
        console.print(f"[red]Failed: {e}[/red]")


if __name__ == "__main__":
    cli()