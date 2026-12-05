# Meridian: agentic stock research you can check

MIT 15.071 The AI Edge, Fall 2026, Project 2 (generative and agentic AI).

Professionals have analysts and terminals; individual investors have headlines and chatbots that state numbers without sources. Meridian is a web app in which a team of Claude agents reads a company's prices, SEC filings, news and prediction-market odds, then writes an analyst-style memo for the investor's strategy. **Every claim cites its source and is fact-checked by a separate model before the memo is shown.** Users research one stock or a whole portfolio, read the reported financials with an AI analysis, and chat with any memo.

> Research, not personalized financial advice.

## System architecture

```
frontend/ (React + Vite) ──HTTP/SSE──► backend/app/ (FastAPI) ──► SQLite
Research · Portfolio · Financials · Chat   api.py → jobs.py           memos, reviews,
                                           (runs survive page loads)  users, tool cache

Research pipeline (pipeline.py), one memo:
  1 gather          no LLM   prices · SEC EDGAR · Finnhub news · Kalshi → evidence with IDs
  2 sentiment       FAST     score each headline for shareholders
  3 analysts ×3     FAST     news & markets | fundamentals & filings | strategy fit, in parallel
  4 lead analyst    STRONG   tool-using agent, ≤3 follow-ups → memo with 6-12 cited claims
  5 verifier        STRONG   checks each claim against only the sources it cites
  portfolio review  FAST     summarizes the memos of all holdings

On a saved memo:
  memo chat           STRONG   streamed answers grounded in everything on the memo page
  financial analysis  STRONG   streamed, cited read of the SEC figures, saved on the memo
```

`FAST_MODEL` defaults to `claude-haiku-5-5` and `STRONG_MODEL` to `claude-sonnet-4-6`. Calls go to the Anthropic API, or to the MIT Parley gateway (same API) when no Anthropic key is set (`llm.py`). Every call is traced with tokens, latency and list-price cost, which the memo shows.

## AI systems

| # | Component | Pattern | Model | Input → output | Code (`backend/app/`) |
|---|---|---|---|---|---|
| 1 | Sentiment scorer | Batch classification, structured output | Fast | Headlines → score (−1..1) and relevance (0..1) per item; relevance-weighted mean and daily trend | `agents/sentiment.py` |
| 2 | Specialist analysts (3) | Parallel agents, structured output | Fast | Evidence of their kind → summary, signal (−2..2), cited claims; the strategy analyst also returns pass / fail / unknown per strategy rule | `agents/analysts.py` |
| 3 | Lead analyst | Tool-using agent (`read_filing`, `search_news`, `peer_fundamentals`), ≤3 calls | Strong | Analyst reports + all evidence → memo: stance, confidence, thesis, bull and bear case, risks, 6-12 cited claims | `agents/lead.py` |
| 4 | Verifier | LLM-as-judge | Strong | Each claim + only its cited sources + strategy rules → supported / partially / unsupported, with a reason | `agents/verifier.py` |
| 5 | Portfolio summarizer | Structured summary | Fast | Per-holding stances, confidence, verification → what stands out, flagged holdings | `portfolio.py` |
| 6 | Memo chat | Grounded generation over the memo's full context (retrieval-free RAG), streamed, prompt-cached | Strong | Memo, analyst reports, fact-check, financial figures, AI analysis, market odds, portfolio review + all sources → cited answer | `chat.py` |
| 7 | Financial analysis | Grounded generation, streamed, saved on the memo | Strong | 10-K/10-Q figures and MD&A / risk-factor excerpts as of the memo date → cited analysis of growth, margins, cash, balance sheet, what to watch | `financials.py` |

**Why retrieval-free RAG for chat.** A memo's sources total a few thousand tokens, so the whole set goes into a cached system block instead of a vector index. The model sees everything the memo was built from and nothing else; citations it returns are checked against the known source IDs.

## Grounding and safeguards

- **Evidence IDs.** Every fetched fact becomes an evidence item with an ID (`fund:revenue_ttm`, `news:3`, `filing:10-Q-2026-10-28:mdna:2`, `market:kxfeddecision-26dec`). Agents may cite only IDs; unknown IDs and filings the lead never opened are stripped before verification.
- **Fact-check on every memo.** The memo shows the share of claims rated supported and a low-reliability banner when more than 30% are unsupported. The lead is instructed to write one checkable fact per claim; judgment goes in the thesis and cases.
- **Structured outputs.** Agents return Pydantic schemas through a forced tool call, so outputs parse or fail loudly.
- **Point-in-time data.** Every tool filters to the memo's as-of date (enforced by `tests/test_leakage.py`), so backtests can't see later data. Kalshi odds exist only live, so past-dated memos get none.
- **Capped confidence.** Missing data (a gap in prices, filings or news, or an analyst reporting insufficient data) caps confidence at 50%.
- **Budget.** Runs target 2 minutes with a hard 5-minute cap; cost per memo is reported (about $0.10-0.20 at list price; typical runs take 60-110 seconds).
- **Advice boundary.** Prompts forbid buy/sell recommendations; outputs are framed as research.

## Data sources (agent tools, `backend/app/data/`, cached in SQLite, filtered to the as-of date)

| Source | What the agents get |
|---|---|
| SEC EDGAR | 10-K/10-Q XBRL figures: latest quarter vs a year earlier, trailing twelve months, balance sheet, five-year history; key MD&A and Risk Factors passages; 8-Ks on request |
| yfinance | Returns, moving averages, 52-week range, volatility; SPY as benchmark |
| Finnhub | Company news, last 30 days |
| Kalshi (public, read-only) | Odds on the next Fed decision, CPI, GDP, recession, and markets on the company (e.g. next EPS) |

## Setup

Requires Python 3.13 with [uv](https://docs.astral.sh/uv/) and Node (tested on 26).

```bash
git clone https://github.com/byujan/meridian-stocks.git && cd meridian-stocks/backend
cp .env.example .env        # then fill in the keys below
uv sync
uv run pytest -q            # optional: 111 tests, fake data sources and LLM, no keys or network
uv run uvicorn app.api:app --port 8000
```

In `backend/.env` (gitignored; never commit it): a model key, either `ANTHROPIC_API_KEY` or `PARLEY_API_KEY` (MIT Parley; the Anthropic key wins if both are set); `FINNHUB_API_KEY` (free at [finnhub.io](https://finnhub.io/register)); and `SEC_USER_AGENT` (your name and email, which the SEC asks for). Kalshi needs no key.

Then, in a second terminal:

```bash
cd meridian-stocks/frontend && npm install && npm run dev
```

Open http://localhost:5173 and create an account. Data lives in a local SQLite file (`backend/app.db`, gitignored), so everyone starts with an empty workspace.

## Usage

- **Research** a ticker under a strategy (optionally as of a past date) and watch the live agent trace. The memo shows stance, confidence, bull and bear case, the strategy checklist, charts, market odds, and each claim with its verdict and sources.
- **Financials tab:** SEC figures as of the memo date beneath a cited AI analysis.
- **Ask about this memo** from either tab; answers cite the page's sources.
- **Portfolio:** research all holdings under one strategy as a single review with flagged holdings; past reviews are kept.
- **Strategies:** Value, Growth, Momentum and Dividend are editable plain-English rule checklists.
- Runs continue on the server if you leave or reload the page. Accounts are local; `ALLOW_SIGNUP=false` stops new sign-ups. CLI (from `backend/`): `uv run python -m app.cli AAPL --strategy value --as-of 2026-06-15`.

## Evaluation

Scripts in `eval/`, run from `backend/` with `uv run --group eval python ../eval/<script>.py`; results go to `eval/results/`.

| Layer | Question | Script |
|---|---|---|
| Faithfulness | Are claims supported by their sources? Does the verifier agree with human labels? vs a plain LLM | `run_faithfulness.py` |
| Sentiment | Does the scorer match labeled sentences (Financial PhraseBank)? | `run_sentiment.py` |
| Backtest | Do stances predict excess returns vs simple baselines? (20 tickers × 4 dates, point-in-time) | `run_backtest.py`, `score_backtest.py` |
| Leakage | Does the model already know what happened after the as-of date? | `leakage_probe.py` |
| Impact | Time and cost per memo | `score_backtest.py` |

Development check of the fact-check changes (4 memos, same stocks and strategies): claims verified rose from 33-58% to 67-92%.

## Repository map

```
backend/app/       api.py (routes) · pipeline.py · portfolio.py · jobs.py · chat.py · financials.py · llm.py · evidence.py · store.py · auth.py
backend/app/agents gather.py · sentiment.py · analysts.py · lead.py · verifier.py · schemas.py
backend/app/data   edgar.py · prices.py · news.py · kalshi.py · cache.py · http.py
backend/tests/     111 tests with fake data sources and a fake LLM (no keys or network)
frontend/src/      pages/ (Landing, Research, Portfolio, Strategies, Auth) · components/ (MemoView, FinancialsView, MarketOdds, MemoChat) · runs.ts
eval/              evaluation scripts · docs/  design spec, implementation plan, demo checklist
```

## Limitations

- The verifier is a model too: it can be wrong and varies between runs, so small samples give rough rates.
- Backtests are small and directional; residual model-memory leakage is possible.
- News is thin for small caps; Kalshi covers some companies only; yfinance's adjusted prices can bias historical P/E slightly.
- Runs in progress live in memory, so a backend restart ends them (finished work is saved).
- Built for your own machine: scrypt-hashed passwords and HttpOnly sessions, but no password reset; a public deployment needs HTTPS (`COOKIE_SECURE=true`).
- Research, not investment advice.
