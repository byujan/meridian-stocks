# Investment Research Agent — Design Spec

**Course:** 15.071 The AI Edge, Fall 2026 — Project 2 (Generative and agentic AI)
**Due:** Tue 2026-12-08 (Demo Day 2026-12-09)
**Status:** Design approved 2026-11-30

## 1. Problem and stakeholder

**Stakeholder:** a self-directed individual investor managing their own portfolio.

**Problem:** professionals research a stock with terminals, analysts, filings and sentiment feeds. Individuals research with headlines, social media and generic chatbots that hallucinate or cite stale numbers. The decision being improved is "should I own, add to, hold or trim this stock, given the strategy I follow?"

**Solution:** a localhost web app where an agentic AI system produces a professional-style, **cited** research memo for a ticker under a chosen strategy, and runs the same research across the user's portfolio.

**Output framing:** research plus a stance (`Bullish | Neutral | Bearish`) with confidence and reasoning. It never says "buy X", and every memo carries a "research, not personalized financial advice" disclaimer.

## 2. Scope

**In scope**
- Research page: ticker + strategy → live agent trace → cited memo, price chart, sentiment-over-time chart.
- Portfolio page: enter holdings → batch research → table of stance, confidence, top flagged development; one-paragraph portfolio summary.
- Strategies page: four presets (value, growth, momentum, dividend) shown as editable plain-English rules.
- Evaluation suite (`eval/`) with three layers (Section 7).

**Out of scope:** authentication, multi-user, brokerage connections, trade execution, alerts/scheduling, cloud deployment.

## 3. Architecture

```
React (Vite, TypeScript) ──HTTP + SSE──► FastAPI (Python 3.11+)
                                           ├── data/     tool layer (all accept as_of)
                                           ├── agents/   gather → sentiment → 3 analysts → lead → verifier
                                           ├── llm.py    Parley (Anthropic-compatible) client wrapper
                                           ├── store.py  SQLite: cache, memos, traces, holdings, strategies
                                           └── api.py    routes
eval/   standalone scripts reusing data/ and agents/; write CSVs + charts to eval/results/
```

### 3.1 LLM access
- Provider: MIT Parley gateway, Anthropic-compatible. Base URL `https://parley.api.mit.edu`, `x-api-key` auth, via the `anthropic` Python SDK with `base_url` overridden.
- Key in `backend/.env` (`PARLEY_API_KEY`), gitignored. A `.env.example` holds placeholders only.
- Model tiers, set in config:
  - `FAST_MODEL` (Haiku): sentiment, analysts, portfolio summary.
  - `STRONG_MODEL`: lead agent and verifier.
  - Exact model IDs are confirmed against Parley's model list on Day 1.
- `llm.py` exposes a single `call(model, system, messages, tools=None, schema=None)`. It handles structured output (Pydantic validation, one retry carrying the validation error), backoff on 429/5xx, and token/latency logging to the trace.

### 3.2 Tool layer (`data/`)
Every function takes `as_of` (an ISO `YYYY-MM-DD` string, so cache keys stay JSON-friendly) and never returns information dated after it. All responses are cached in SQLite keyed by (function, args).

| Function | Source | Notes |
|---|---|---|
| `get_price_history(ticker, as_of, lookback_days=365)` | yfinance | Daily OHLCV up to `as_of`. Also used for returns and the SPY benchmark. |
| `get_fundamentals(ticker, as_of)` | SEC EDGAR XBRL `companyfacts` | Point-in-time: only facts whose `filed` date ≤ `as_of`. Derives P/E (with price), revenue growth YoY, gross/operating margin, debt/equity, dividend yield. |
| `get_news(ticker, as_of, days=30)` | Finnhub `company-news` (free key, `FINNHUB_API_KEY`) | Headline, summary, source, datetime, url, filtered to ≤ `as_of`. |
| `list_filings(ticker, as_of)` / `get_filing_text(accession, section?)` | SEC EDGAR submissions + documents | 10-K/10-Q/8-K. Text truncated to a token budget. EDGAR requires a generic descriptive User-Agent. |
| `resolve_ticker(ticker)` | EDGAR `company_tickers.json` | Validates the ticker and maps it to a CIK. |

### 3.3 Evidence store
Every fetched item is registered as evidence with a stable ID (`price:summary`, `fund:pe_ratio`, `news:7`, `filing:8k-2026-10-03`) and content. Agents may only cite evidence IDs, and the verifier checks claims against the cited content.

### 3.4 Agents (`agents/`)
Each agent = system prompt + Pydantic output schema + allowed tools.

1. **Gather** (no LLM): runs all tools, builds the evidence store.
2. **Sentiment scorer** (FAST, batched ~20 items per call): per news item `{score: -1..1, relevance: 0..1, reason}`. It can be swapped for FinBERT if the Layer 2 eval favors it.
3. **Analysts**, run in parallel (FAST). Each returns `{summary, claims: [{text, evidence_ids}], signal: -2..2}`.
   - *News & Sentiment*: key developments and sentiment trend.
   - *Fundamentals*: health and valuation.
   - *Strategy Fit*: evaluates each rule of the chosen strategy → `rules: [{rule, pass|fail|unknown, evidence_ids}]`.
4. **Lead** (STRONG). Reads the analyst outputs. It may call follow-up tools (`get_filing_text`, `get_news` with a wider window, `get_fundamentals` for a peer ticker), at most **3 calls**. It outputs a memo: `{stance, confidence: 0..1, thesis, bull_case, bear_case, risks, strategy_fit_summary, claims: [{text, evidence_ids}]}`.
5. **Verifier** (STRONG). For each memo claim → `supported | unsupported | partially` plus a reason. Unsupported claims are flagged ⚠ in the UI. `faithfulness = supported / total`. If unsupported claims exceed 30%, the memo shows a "low reliability" banner.
6. **Persist** the memo and full trace (prompts, tool calls, tokens, latency, cost estimate).

**Portfolio run:** the research pipeline per holding, concurrency 2, then one FAST call writes a portfolio summary from the stances.

### 3.5 API (`api.py`)
- `POST /api/research` `{ticker, strategy_id, as_of?}` → SSE stream of step events, ending in a `memo` event.
- `GET /api/memos`, `GET /api/memos/{id}` (includes trace and evidence).
- `GET/PUT /api/portfolio`, `POST /api/portfolio/run` (SSE).
- `GET/PUT /api/strategies`.
- `GET /api/prices/{ticker}` and `GET /api/sentiment/{memo_id}` for charts.

### 3.6 Frontend
Vite + React + TypeScript, Recharts for charts.
- **Research page:** live step-by-step trace panel; memo with stance badge, confidence, faithfulness score, inline citation chips that open the evidence; price chart; sentiment chart.
- **Portfolio page:** holdings editor, run button, results table, summary.
- **Strategies page:** edit rule text per preset.
- **Cached replay:** previously saved runs can be reopened instantly, for the demo video.

## 4. Strategies (presets)
Plain-English rules stored in SQLite and passed to the Strategy Fit analyst:
- **Value:** P/E below 20 (proxy for the market median); positive free cash flow; total liabilities-to-equity < 1.5 (proxy for debt/equity < 1, since XBRL debt tagging is inconsistent); price more than 15% below its 52-week high.
- **Growth:** revenue growth YoY > 15%; gross margin above the prior fiscal year; news sentiment positive on balance.
- **Momentum:** price above 200-day MA; 6-month return > SPY's; sentiment trend non-negative.
- **Dividend:** dividend yield > 2.5%; diluted EPS exceeds dividends per share; no dividend cut versus the prior fiscal year.

Fundamentals come from annual 10-K facts, so they can be up to a year old; this is listed as a limitation.

## 5. Error handling
| Condition | Behavior |
|---|---|
| Unknown ticker | 400 with a clear message before any LLM call. |
| Source down / empty (e.g. no news) | Section marked "insufficient data"; lead told; confidence capped at 0.5; run continues. |
| Malformed LLM output | One retry with the validation error; then the step fails visibly in the trace and the run ends with an error event. |
| 429 / 5xx / timeout | Exponential backoff (3 tries); per-run timeout 120 s. |
| Verifier unsupported rate > 30% | Memo shown with a "low reliability" banner, not hidden. |

## 6. Data and storage
SQLite file `backend/app.db`, with tables `cache`, `memos`, `holdings`, `strategies`. Each memo row stores the full record as JSON, including its trace and evidence; separate tables aren't needed because those are only ever read alongside their memo. No PII. The repo contains no keys and no cached proprietary data beyond what is needed to reproduce the eval.

## 7. Evaluation (`eval/`)

### Layer 1 — Faithfulness
- **Run set:** 20 tickers across sectors and market caps (including 1–2 high-attention "meme" names) × 4 as-of dates = 80 memos.
- **Automatic metric:** mean verifier faithfulness.
- **Judge validation:** the team hand-labels ~100 sampled claims; report verifier–human agreement (accuracy, Cohen's κ).
- **Baseline:** same STRONG model, same question, no tools (simulates a retail investor asking a chatbot). Its factual claims are hand-checked against the evidence. Report % wrong or stale, ours vs baseline.

### Layer 2 — Sentiment
- **Data:** Financial PhraseBank, `sentences_allagree` subset, ~500-sentence sample.
- **Systems:** Haiku scorer, VADER, Loughran–McDonald lexicon, FinBERT (`ProsusAI/finbert`).
- **Metrics:** accuracy, macro-F1, cost and latency per 1k items. The winner becomes the production scorer.

### Layer 3 — Backtest
- Same 80 runs. Outcome = 1-month and 3-month excess return over SPY after `as_of`.
- **Baselines:** always-Bullish; momentum rule (price > 200-day MA → Bullish); sentiment-only rule.
- **Metrics:** directional hit rate, mean excess return by stance (Bullish − Bearish spread), confidence calibration, with bootstrap 95% CIs.
- **Leakage controls:**
  - `as_of` filtering in every tool, enforced by a test.
  - Point-in-time EDGAR fundamentals.
  - Leakage probe: ask the model, with no data, about the stock's move after `as_of`; flag dates where it answers correctly with specificity.
  - As-of dates chosen as recent as 3-month windows allow (≈ June–Aug 2026).
- **Framing:** a small-sample directional check, not a claim of market-beating returns.

### Impact metrics (from traces)
Wall-clock time per memo and per portfolio run; dollar cost per memo, using published per-token prices as a proxy; compared with an estimated analyst write-up time.

### Software tests (pytest)
- Leakage test: no tool returns items dated after `as_of`.
- Schema tests for every agent output model.
- End-to-end pipeline test with a fake LLM client.
- API smoke tests per endpoint.
- The frontend is covered by a manual demo checklist.

## 8. Repository layout
```
investment-research-agent/
  README.md              one page, for an ML engineer: architecture, setup, usage, eval results
  backend/  app/{api.py, llm.py, store.py, config.py, data/, agents/}  tests/  .env.example  pyproject.toml
  frontend/ src/{pages/, components/, api.ts}  package.json
  eval/     tickers.csv  run_sentiment.py  run_backtest.py  leakage_probe.py  score_backtest.py  run_faithfulness.py  results/  labels/
  docs/superpowers/specs/  docs/superpowers/plans/
```
`.gitignore` covers `.env`, `app.db`, `node_modules`, `__pycache__`, and large eval caches.

## 9. Schedule (feature freeze Sat 12/5)
| Day | Milestone |
|---|---|
| Mon 11/30 | Spec + plan; scaffold; Parley call working; model IDs confirmed. |
| Tue 12/1 | Tool layer with `as_of`, cache, leakage test; eval datasets downloaded. |
| Wed 12/2 | Sentiment, analysts, lead, verifier working end-to-end from the CLI. |
| Thu 12/3 | API + SSE; Research page; sentiment eval run (settles the scorer). |
| Fri 12/4 | Portfolio + Strategies pages; launch the 80-memo backtest overnight. |
| Sat 12/5 | **Freeze.** Faithfulness + baseline runs; hand-labeling. |
| Sun 12/6 | Analysis, charts, failure cases; deck + README draft. |
| Mon 12/7 | 2-minute video from cached runs; polish. |
| Tue 12/8 | Buffer; submit. |

**Team split:** Backend/agents (critical path) · Frontend + video · Eval + deck/impact story (starts Day 1 on Layer 2).

**Cut order if behind:** Strategies page editing → portfolio summary call → peer-comparison follow-up tool. The ticker memo, verifier and all three eval layers are never cut. If EDGAR XBRL is harder than expected, the backtest shrinks to ~10 large caps.

## 10. Risks and limitations to report
- LLM judge bias: mitigated by human-labeled agreement, but still present.
- Backtest has a small sample and possible residual knowledge leakage; results are directional only.
- Free news API coverage is thin for small caps.
- Not investment advice; a stance can be confidently wrong, and the UI says so.
- Parley availability and rate limits during demo: mitigated by cached replay.
