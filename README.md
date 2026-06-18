# Stock Screener

Top-down stock screening tool: VIX → Macro → P/E → Fundamentals → Technicals

## Architecture

- **Frontend**: React + TypeScript + Vite + Lightweight Charts + Recharts
- **Backend**: Python + FastAPI + yfinance + FRED API + Alpha Vantage
- **Data**: Free APIs, cached persistently on disk with background refresh
- **CLI**: Rich terminal interface for screening and analysis
- **Package manager**: `uv` (backend), `npm` (frontend)

## Setup

### 1. Get API Keys

- **FRED API** (required — macro data): https://fred.stlouisfed.org/docs/api/api_key.html
- **Alpha Vantage** (recommended — quarterly EPS for proper P/E calculation): https://www.alphavantage.co/support/#api-key

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your API keys
```

### 3. Run with Docker

```bash
docker-compose up --build
```

### 4. Run Locally (without Docker)

**Backend:**
```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev
```

Then open **http://localhost:5173**

## CLI

```bash
cd backend

# Screen ETFs
uv run stock-screener etfs --mode fast --top 10
uv run stock-screener etfs --mode full --top 5

# Screen individual stocks
uv run stock-screener stocks --top 10

# Symbol detail
uv run stock-screener info AAPL

# P/E history chart
uv run stock-screener pe-history SPY --period 5y

# ETF holdings P/E estimation
uv run stock-screener holdings XLK

# Cache management
uv run stock-screener cache stats
uv run stock-screener cache cleanup
uv run stock-screener cache nuke
```

## How It Works

### Background Data Jobs

On startup, the backend runs background jobs to pre-fetch and cache all data:

| Job | Frequency | What it does |
|-----|-----------|-------------|
| VIX + Macro | Every 15 min | Fetches VIX, yield curve, Fed rate, CPI from FRED |
| Prices | Every 15 min | Fetches current prices for all ETFs & stocks via Yahoo v8 API |
| P/E & Fundamentals | Every 6 hours | Fetches P/E ratios and fundamental data via yfinance |
| EPS & P/E Percentiles | Every 24 hours | Fetches quarterly EPS from Alpha Vantage, computes proper trailing P/E |

API endpoints read **only from cache** — responses are instant.

### P/E Percentile Calculation (Val%)

The **Val%** column shows where a stock's current P/E sits in its 5-year history:
- **0%** = cheapest P/E in 5 years (strong buy signal)
- **100%** = most expensive P/E in 5 years (expensive)

**Proper method** (when Alpha Vantage key is set):
1. Fetch quarterly EPS from Alpha Vantage
2. Compute trailing 12-month EPS at each date (sum of last 4 quarters)
3. P/E(date) = Price(date) / Trailing_12M_EPS(date)
4. Percentile = % of historical P/Es ≤ current P/E

**Fallback** (when Alpha Vantage is unavailable):
- P/E(t) ≈ P/E(current) × P(t) / P(current) (flat-earnings approximation)
- Labeled as estimated in the UI

### Screening Pipeline

| Layer | Signal | Weight | Data Source |
|-------|--------|--------|-------------|
| 1. VIX Regime | VIX level (>35 extreme, 25-35 high, 15-25 elevated, <15 calm) | 30% | Yahoo Finance |
| 2. Macro | Yield curve, Fed rate, CPI trend | 15% | FRED |
| 3. P/E Percentile | 5-year historical P/E rank | 25% | Yahoo Finance + Alpha Vantage |
| 4. Fundamentals* | D/E, FCF, earnings surprise, profit margin | 15% | Yahoo Finance |
| 5. Technicals | RSI(14), 200-SMA, volume spike | 15% | Computed from Yahoo prices |

*Fundamentals only apply to individual stocks, not ETFs.

## API Endpoints

- `GET /api/health` — Health check + cache stats
- `GET /api/jobs/status` — Background job status
- `POST /api/jobs/refresh` — Trigger manual data refresh
- `GET /api/macro/vix` — Current VIX regime
- `GET /api/macro/summary` — Macro signal summary
- `GET /api/etfs/screen` — Full ETF screen (with technicals)
- `GET /api/etfs/screen/fast` — Quick screen (prices only)
- `GET /api/stocks/screen` — Individual stocks screen
- `GET /api/stocks/detail/{symbol}` — Stock detail
- `GET /api/stocks/etf-holdings/{etf_symbol}` — Top holdings of an ETF

## Configuration

All thresholds, ETF/stock lists, scoring weights, and known P/E values are in `shared/config.yaml`.

## License

Personal/educational use only. Not financial advice.