# Research Desk: agentic investment research for individual investors

15.071 The AI Edge, Fall 2026, Project 2. A localhost web app where a team of Claude agents writes **cited, fact-checked** research memos on a stock (or a whole portfolio) for an individual investor following a chosen strategy.

> Research, not personalized financial advice.

## Architecture

```
React (Vite) ──SSE──► FastAPI ──► pipeline:
   gather (no LLM) → sentiment (FAST) → 3 analysts in parallel (FAST) → lead agent + ≤3 tool calls (STRONG) → verifier (STRONG)
                     tools: yfinance prices · SEC EDGAR (10-K/10-Q XBRL figures, MD&A and risk-factor excerpts) · Finnhub news · Kalshi odds
                     every tool is filtered to an as_of date and cached in SQLite
```

- **Evidence IDs.** Every fetched fact gets an ID (`fund:revenue`, `news:3`). Agents may only cite IDs, and the verifier checks each memo claim against the cited text. The memo shows the share of claims verified and a low-reliability banner when more than 30% are unsupported.
- **Point-in-time data.** `as_of` filtering in every tool (enforced by `tests/test_leakage.py`) makes historical backtests leak-free with respect to *data*. Model-memory leakage is probed separately.
- **SEC filings.** From EDGAR XBRL: annual 10-K figures, the latest quarter vs the same quarter a year earlier (Q4 derived as full year minus nine months), trailing-twelve-month figures (last 10-K plus 10-Q year-to-date minus the prior-year span), the latest balance sheet and a five-year history. P/E uses trailing-twelve-month EPS when a 10-Q is newer than the 10-K. The most substantive passages of the latest 10-K MD&A and Risk Factors and the latest 10-Q MD&A become citable sources (`filing:10-Q-2026-10-28:mdna:2`).
- **Prediction markets.** For memos dated today, Kalshi's public market data (no account, read-only) adds market-implied odds as citable `market:` sources: the next Fed decision, CPI, GDP and recession, plus up to four active markets on the company itself (e.g. its next EPS or revenue). Odds are only available live, so backtests with a past as-of date get none, and Kalshi being down never fails a memo. Memos show them in a Market odds section.
- **Background runs.** Research and portfolio runs execute as server-side jobs (`app/jobs.py`). Leaving the page, or reloading it, doesn't stop a run: the sidebar lists runs in progress and pages reattach and replay their progress (`GET /api/runs`, `GET /api/runs/{id}/events?after=N`). The last finished portfolio run is saved (`GET /api/portfolio/last`). Runs are held in memory, so restarting the backend ends any in progress.
- **Models.** Via the MIT Parley gateway (Anthropic-compatible): `FAST_MODEL` for bulk work, `STRONG_MODEL` for judgment. Set both in `backend/.env`.

## Setup

Requirements: Python 3.13 with [uv](https://docs.astral.sh/uv/), and Node (tested on 26).

**1. Clone the repo**

```bash
git clone https://github.com/byujan/meridian-stocks.git
cd meridian-stocks
```

**2. Configure the backend.** Copy the example settings, then edit `backend/.env`:

```bash
cd backend
cp .env.example .env
```

- A model key: `ANTHROPIC_API_KEY` (your own Anthropic key) or `PARLEY_API_KEY` (MIT Parley). One is enough; the Anthropic key wins if both are set.
- `FINNHUB_API_KEY`: a free key from [finnhub.io](https://finnhub.io/register), for news.
- `SEC_USER_AGENT`: your name and email. The SEC asks for this; no key is needed.
- Kalshi market data needs no key.

`backend/.env` is gitignored; never commit it.

**3. Start the backend** (from `backend/`):

```bash
uv sync
uv run pytest -q            # optional: 111 tests, no keys or network needed
uv run uvicorn app.api:app --port 8000
```

**4. Start the frontend** in a second terminal (from `frontend/`):

```bash
npm install
npm run dev                 # http://localhost:5173
```

**5. Open http://localhost:5173 and create an account.** Memos, holdings and reviews are stored in a local SQLite database (`backend/app.db`, gitignored), so each person starts with their own empty workspace.

CLI: `cd backend && uv run python -m app.cli AAPL --strategy value --as-of 2026-06-15`

## Usage

- **Research:** a ticker plus a strategy (and an optional past as-of date) gives a live agent trace and a memo with stance, confidence, bull/bear case, a strategy-rule checklist, charts and clickable sources.
- **Portfolio:** enter holdings and research them all (2 at a time) to get a table of stances plus a summary of flagged holdings. A portfolio is reviewed as a whole: its memos are grouped as one review in Recent memos, each memo links back to its review, and past reviews are listed on the Portfolio page.
- **Financials tab:** each memo has a Financials tab with the company's SEC figures as of the memo's date: last twelve months, the latest quarter vs a year earlier, five years of annual results, the balance sheet, the filing excerpts the analysts read, and links to the filings. At the top, an AI analysis of those figures (growth, margins, cash, balance sheet, management's account, what to watch) with every number cited; it is written the first time the tab is opened, saved on the memo, and can be rewritten.
- **Strategies:** edit the plain-English rules the Strategy Fit analyst checks.
- **Ask about a memo:** chat with any memo, from either tab; answers come only from what the memo page shows (the memo, its Financials tab and AI analysis, market odds, and the portfolio review it belongs to) and cite their sources.
- **Accounts:** sign in with a local username and password. Each account has its own memos, chats and holdings; strategies are shared. The first account created also receives any memos and holdings saved before accounts existed. Set `ALLOW_SIGNUP=false` in `backend/.env` to stop new sign-ups (the first account can always be created).

## Evaluation (`eval/`, run from `backend/` with `uv run --group eval python ../eval/<script>.py`)

| Layer | Question | Result |
|---|---|---|
| Faithfulness | Are memo claims supported by their sources? | pending — run `run_faithfulness.py analyze` |
| Sentiment | Is news sentiment scored accurately? | pending — run `run_sentiment.py` |
| Backtest | Do stances line up with later returns? | pending — run `run_backtest.py` + `leakage_probe.py` + `score_backtest.py` |
| Impact | Time and cost per memo | pending — run `run_backtest.py` + `score_backtest.py` |

Scripts: `run_sentiment.py`, `run_backtest.py` (resumable), `leakage_probe.py`, `score_backtest.py`, `run_faithfulness.py {summary|make-labels|baseline|analyze}`.

`score_backtest.py` scores every system on the same rows within each subset. Besides all runs, it reports a matched **agent-directional rows** subset (runs with a Bullish or Bearish stance), so the agent is compared with the baselines on like-for-like rows.

## Limitations

- Small backtest sample (20 tickers × 4 dates), so results are directional only.
- Possible residual model-memory leakage: see `eval/results/leakage_probe.csv` (created by `leakage_probe.py`).
- The LLM verifier can be wrong; its agreement with human labels is reported above.
- Free news coverage is thin for small caps.
- Annual-only fundamentals can be up to a year stale.
- Prices are split- and dividend-adjusted by yfinance. Returns are unaffected, but past price levels shift after later splits/dividends, which can bias P/E and dividend yield for historical as-of dates. Checked: none of the 20 backtest tickers split after 2026-05-15.
- Runs target 2 minutes; a hard 5-minute cap is checked between pipeline stages, and slower runs are flagged, not discarded.
- Backtest confidence intervals are cluster-bootstrapped over only 4 as-of dates, so they are coarse.
- The faithfulness comparison mixes two judgments (our claims against cited sources, and the plain-LLM baseline against ground truth). Both like-for-like rates are reported.
- Accounts are built for running on your own machine: passwords are scrypt-hashed and sessions use HttpOnly cookies, but there is no password reset, and a public deployment would also need HTTPS (`COOKIE_SECURE=true`).
- Not investment advice.
