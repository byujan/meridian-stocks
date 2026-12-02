# Research Desk: agentic investment research for individual investors

15.071 The AI Edge, Fall 2026, Project 2. A localhost web app where a team of Claude agents writes **cited, fact-checked** research memos on a stock (or a whole portfolio) for an individual investor following a chosen strategy.

> Research, not personalized financial advice.

## Architecture

```
React (Vite) ──SSE──► FastAPI ──► pipeline:
   gather (no LLM) → sentiment (FAST) → 3 analysts in parallel (FAST) → lead agent + ≤3 tool calls (STRONG) → verifier (STRONG)
                     tools: yfinance prices · SEC EDGAR XBRL point-in-time fundamentals + filings · Finnhub news
                     every tool is filtered to an as_of date and cached in SQLite
```

- **Evidence IDs.** Every fetched fact gets an ID (`fund:revenue`, `news:3`). Agents may only cite IDs, and the verifier checks each memo claim against the cited text. The memo shows the share of claims verified and a low-reliability banner when more than 30% are unsupported.
- **Point-in-time data.** `as_of` filtering in every tool (enforced by `tests/test_leakage.py`) makes historical backtests leak-free with respect to *data*. Model-memory leakage is probed separately.
- **Models.** Via the MIT Parley gateway (Anthropic-compatible): `FAST_MODEL` for bulk work, `STRONG_MODEL` for judgment. Set both in `backend/.env`.

## Setup

Requirements: Python 3.13 + [uv](https://docs.astral.sh/uv/), Node 26 (tested).

```bash
cd backend
cp .env.example .env        # add PARLEY_API_KEY, FINNHUB_API_KEY (free), SEC_USER_AGENT
uv sync
uv run pytest -q
uv run uvicorn app.api:app --port 8000
```

```bash
cd frontend
npm install
npm run dev                 # http://localhost:5173
```

CLI: `cd backend && uv run python -m app.cli AAPL --strategy value --as-of 2026-06-15`

## Usage

- **Research:** a ticker plus a strategy (and an optional past as-of date) gives a live agent trace and a memo with stance, confidence, bull/bear case, a strategy-rule checklist, charts and clickable sources.
- **Portfolio:** enter holdings and research them all (2 at a time) to get a table of stances plus a summary of flagged holdings.
- **Strategies:** edit the plain-English rules the Strategy Fit analyst checks.
- **Ask about a memo:** chat with any memo; answers come only from that memo's sources and cite them.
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
