# Investment Research Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a localhost web app where a multi-agent Claude system writes cited, verified research memos on stocks for an individual investor (single ticker + portfolio), plus an evaluation suite proving whether it works.

**Architecture:** FastAPI backend with a tool layer (yfinance, SEC EDGAR, Finnhub) where every tool is filtered to an `as_of` date and cached in SQLite. A pipeline runs gather → sentiment → 3 parallel analysts → lead agent (≤3 follow-up tool calls) → verifier, streaming progress to a React frontend over Server-Sent Events. Standalone `eval/` scripts reuse the same code for sentiment, faithfulness and backtest evaluation.

**Tech Stack:** Python 3.13 + uv, FastAPI, Pydantic v2, anthropic SDK (pointed at MIT Parley), yfinance, httpx, BeautifulSoup, SQLite (stdlib), pytest · React 19 + TypeScript + Vite, react-router-dom, Recharts · eval: transformers (FinBERT), vaderSentiment, pysentiment2, scikit-learn, matplotlib.

**Spec:** `docs/superpowers/specs/2026-11-30-investment-research-agent-design.md`

## Global Constraints

- Project root: `/Users/peter/repos/investment-research-agent`. Backend in `backend/`, frontend in `frontend/`, evaluation in `eval/`.
- Python ≥ 3.13 managed with `uv`; Node 26 / npm 11.
- Secrets (`PARLEY_API_KEY`, `FINNHUB_API_KEY`) live **only** in `backend/.env`, which is gitignored. Never commit keys, never print them, never put them in URLs.
- Parley: Anthropic-compatible, base URL `https://parley.api.mit.edu`, `x-api-key` auth (the anthropic SDK default).
- Models come from config: `FAST_MODEL` (default `claude-haiku-4-5`) for sentiment, analysts and portfolio summary; `STRONG_MODEL` (default `claude-sonnet-4-5`) for the lead and verifier. Task 1 confirms the IDs against Parley.
- Every data tool takes `as_of` as an ISO date string (`"YYYY-MM-DD"`) and **never returns anything dated after it**.
- Lead agent: at most **3** follow-up tool calls. Per-run timeout: **120 s**. Low-reliability banner when unsupported claims are **> 30%**.
- Confidence is capped at **0.5** when any data source is missing or empty, or any analyst reports insufficient data.
- Stance enum is exactly `Bullish | Neutral | Bearish`.
- Every memo carries this disclaimer verbatim: `This is AI-generated research for educational purposes, not personalized financial advice. It can be wrong; verify before making investment decisions.`
- Localhost only: backend `127.0.0.1:8000`, frontend `localhost:5173` (Vite proxies `/api`).
- SEC requests send a generic `User-Agent` from `SEC_USER_AGENT` in `.env` (no personal email in code).
- Run backend commands from `backend/`: `uv run pytest -q`, `uv run uvicorn app.api:app --reload --port 8000`.

## Schedule mapping

| Day | Tasks | Owner |
|---|---|---|
| Mon 11/30 | 1, 2 | Backend |
| Tue 12/1 | 3, 4, 5, 6 | Backend · Eval starts Task 15 setup |
| Wed 12/2 | 7, 8, 9, 10, 11 | Backend |
| Thu 12/3 | 12, 13 · 15 run | Backend + Frontend · Eval |
| Fri 12/4 | 14 · 16 launched overnight | Frontend · Eval |
| Sat 12/5 | **Freeze** · 17 | Eval (all hand-label) |
| Sun 12/6 – Tue 12/8 | 18, deck, video | All |

Tasks 13–14 (frontend) only depend on the API contract in Task 12; Task 15 (sentiment eval) only depends on Task 7.

## File structure

```
investment-research-agent/
  .gitignore
  README.md                                   (Task 18)
  docs/demo-checklist.md                      (Task 18)
  backend/
    pyproject.toml  .env.example  .env (local only)
    scripts/smoke_llm.py                      Parley connectivity + model ID check
    app/
      __init__.py
      config.py        Settings, get_settings(), estimate_cost()
      store.py         SQLite: cache, memos, holdings, strategies
      evidence.py      Evidence model + EvidenceStore (citable IDs)
      llm.py           ToolSpec, Trace, LLM protocol, ParleyLLM (structured output + tool loop)
      strategies.py    preset strategies, list/get/update
      pipeline.py      run_research() event generator
      portfolio.py     run_portfolio() event generator
      api.py           FastAPI routes + SSE
      cli.py           command-line research run
      data/
        __init__.py
        cache.py       @cached decorator (SQLite)
        http.py        httpx helpers; throttled SEC requests
        prices.py      yfinance history + price summary
        edgar.py       ticker→CIK, point-in-time fundamentals, filings
        news.py        Finnhub company news
      agents/
        __init__.py
        schemas.py     Pydantic outputs for all agents
        gather.py      runs all tools, builds evidence
        sentiment.py   batch news sentiment scoring
        analysts.py    news / fundamentals / strategy analysts
        lead.py        lead agent + follow-up tools
        verifier.py    claim-by-claim fact check
    tests/
      conftest.py  fake_sources.py  fakes.py
      test_config.py test_store.py test_prices.py test_edgar.py test_news.py test_leakage.py
      test_llm.py test_sentiment.py test_gather.py test_analysts.py test_lead.py test_verifier.py
      test_pipeline.py test_api.py
  frontend/
    package.json tsconfig.json vite.config.ts index.html
    src/ main.tsx App.tsx api.ts index.css
         pages/ResearchPage.tsx pages/PortfolioPage.tsx pages/StrategiesPage.tsx
         components/MemoView.tsx components/TraceLog.tsx components/Charts.tsx components/StanceBadge.tsx
  eval/
    common.py tickers.csv
    run_sentiment.py run_backtest.py leakage_probe.py score_backtest.py run_faithfulness.py
    data/ results/ labels/
```

---

### Task 1: Project scaffold, config and Parley connectivity

**Files:**
- Create: `.gitignore`, `backend/pyproject.toml`, `backend/.env.example`, `backend/app/__init__.py`, `backend/app/config.py`, `backend/scripts/smoke_llm.py`
- Test: `backend/tests/conftest.py`, `backend/tests/test_config.py`

**Interfaces:**
- Produces: `app.config.Settings` (fields `parley_api_key, parley_base_url, finnhub_api_key, sec_user_agent, fast_model, strong_model, app_db_path: Path, max_followup_calls=3, run_timeout_s=120, low_reliability_threshold=0.30`), `get_settings() -> Settings` (lru-cached; tests call `get_settings.cache_clear()`), `estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float`.
- Produces: autouse pytest fixture giving every test a temp SQLite DB and fake keys.

- [ ] **Step 1: Initialize git and the root ignore file**

```bash
cd /Users/peter/repos/investment-research-agent
git init -b main
```

Create `.gitignore`:

```gitignore
# secrets
.env
# python
__pycache__/
.venv/
*.pyc
.pytest_cache/
# app data
backend/app.db
# node
node_modules/
frontend/dist/
# eval caches (results and labels ARE committed)
eval/data/
.DS_Store
```

- [ ] **Step 2: Create the backend project and install dependencies**

Create `backend/pyproject.toml`:

```toml
[project]
name = "investment-research-agent"
version = "0.1.0"
description = "Agentic investment research assistant (15.071 Project 2)"
requires-python = ">=3.13"
dependencies = []

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["app"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

```bash
cd backend
mkdir -p app/data app/agents tests scripts
touch app/__init__.py app/data/__init__.py app/agents/__init__.py
uv add anthropic fastapi "uvicorn[standard]" pydantic pydantic-settings httpx yfinance pandas beautifulsoup4
uv add --dev pytest
uv add --group eval vaderSentiment pysentiment2 transformers torch scikit-learn matplotlib
```

Expected: `uv.lock` created, `.venv/` created, no errors.

- [ ] **Step 3: Create `backend/.env.example` and your local `.env`**

```dotenv
# Copy to backend/.env and fill in. backend/.env is gitignored — never commit it.
PARLEY_API_KEY=sk-parley-v1-REPLACE_ME
PARLEY_BASE_URL=https://parley.api.mit.edu
FINNHUB_API_KEY=REPLACE_ME            # free key from https://finnhub.io/register
SEC_USER_AGENT="InvestmentResearchAgent student-project contact@example.com"   # SEC asks for a name + contact
FAST_MODEL=claude-haiku-4-5
STRONG_MODEL=claude-sonnet-4-5
```

```bash
cp .env.example .env
```

Then **the human** edits `backend/.env` and pastes the real Parley and Finnhub keys and a contact address for `SEC_USER_AGENT`. (Agents: do not write keys into any file yourself.)

- [ ] **Step 4: Write the failing tests**

`backend/tests/conftest.py`:

```python
import pytest

from app.config import get_settings


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    """Every test gets its own SQLite file and fake keys; real .env values are overridden."""
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("PARLEY_API_KEY", "test-key")
    monkeypatch.setenv("FINNHUB_API_KEY", "test-finnhub")
    monkeypatch.setenv("FAST_MODEL", "claude-haiku-4-5")
    monkeypatch.setenv("STRONG_MODEL", "claude-sonnet-4-5")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
```

`backend/tests/test_config.py`:

```python
import pytest

from app.config import estimate_cost, get_settings


def test_settings_read_env(tmp_path):
    s = get_settings()
    assert s.app_db_path == tmp_path / "test.db"
    assert s.parley_api_key == "test-key"
    assert s.max_followup_calls == 3
    assert s.run_timeout_s == 120
    assert s.low_reliability_threshold == pytest.approx(0.30)


def test_estimate_cost_known_and_unknown_model():
    assert estimate_cost("claude-haiku-4-5", 1_000_000, 0) == pytest.approx(1.0)
    assert estimate_cost("claude-haiku-4-5", 0, 1_000_000) == pytest.approx(5.0)
    assert estimate_cost("some-unknown-model", 1000, 1000) == 0.0
```

- [ ] **Step 5: Run tests to verify they fail**

Run: `uv run pytest tests/test_config.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.config'`

- [ ] **Step 6: Implement `backend/app/config.py`**

```python
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    parley_api_key: str = ""
    parley_base_url: str = "https://parley.api.mit.edu"
    finnhub_api_key: str = ""
    sec_user_agent: str = "InvestmentResearchAgent student-project contact@example.com"
    fast_model: str = "claude-haiku-4-5"
    strong_model: str = "claude-sonnet-4-5"
    app_db_path: Path = BACKEND_DIR / "app.db"
    max_followup_calls: int = 3
    run_timeout_s: int = 120
    low_reliability_threshold: float = 0.30


@lru_cache
def get_settings() -> Settings:
    return Settings()


# USD per million tokens (input, output). Public list prices, used only as a cost proxy:
# Parley is free to students, but the impact analysis reports what a run would cost at list price.
MODEL_PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-4-5": (1.0, 5.0),
    "claude-sonnet-4-5": (3.0, 15.0),
    "claude-opus-4-8": (5.0, 25.0),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = MODEL_PRICES.get(model, (0.0, 0.0))
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000
```

- [ ] **Step 7: Run tests to verify they pass**

Run: `uv run pytest tests/test_config.py -q`
Expected: `2 passed`

- [ ] **Step 8: Create the Parley smoke script and confirm model IDs**

`backend/scripts/smoke_llm.py`:

```python
"""Check Parley access and confirm model IDs.

Usage (from backend/): uv run python scripts/smoke_llm.py
"""
import anthropic

from app.config import get_settings

s = get_settings()
if not s.parley_api_key:
    raise SystemExit("PARLEY_API_KEY is missing from backend/.env")

client = anthropic.Anthropic(api_key=s.parley_api_key, base_url=s.parley_base_url)

try:
    print("Models offered:", [m.id for m in client.models.list(limit=100).data])
except Exception as exc:  # Parley may not expose the models endpoint
    print("Model listing unavailable:", type(exc).__name__)

for model in dict.fromkeys([s.fast_model, s.strong_model]):
    reply = client.messages.create(
        model=model, max_tokens=20, messages=[{"role": "user", "content": "Reply with the word OK."}]
    )
    print(f"{model} -> {reply.content[0].text.strip()!r} (in={reply.usage.input_tokens}, out={reply.usage.output_tokens})")
```

Run: `uv run python scripts/smoke_llm.py`
Expected: both models reply `'OK'`. If a model ID is rejected, pick the closest ID from the "Models offered" list, put it in `backend/.env` **and** in `.env.example`, and add its list price to `MODEL_PRICES`.

- [ ] **Step 9: Commit**

```bash
cd /Users/peter/repos/investment-research-agent
git add .gitignore docs backend/pyproject.toml backend/uv.lock backend/.env.example backend/app backend/tests backend/scripts
git status --short | grep -q "\.env$" && echo "STOP: .env is staged" || git commit -m "chore: scaffold backend, config and Parley smoke test"
```

---

### Task 2: SQLite store and tool cache

**Files:**
- Create: `backend/app/store.py`, `backend/app/data/cache.py`
- Test: `backend/tests/test_store.py`

**Interfaces:**
- Consumes: `get_settings().app_db_path`
- Produces (`app.store`): `cache_get(key: str) -> Any | None`, `cache_set(key: str, value: Any) -> None`, `save_memo(record: dict) -> str` (assigns `id`/`created_at` if missing), `get_memo(memo_id: str) -> dict | None`, `list_memos(limit: int = 50) -> list[dict]` (keys `id, ticker, strategy_id, as_of, created_at, stance, faithfulness`), `get_holdings() -> list[dict]` (`{ticker, shares}`), `set_holdings(holdings: list[dict]) -> None`, `list_strategy_rows() -> list[dict]`, `get_strategy_row(sid: str) -> dict | None`, `upsert_strategy(s: dict) -> None` (strategy dict = `{id, name, description, rules: list[str]}`).
- Produces (`app.data.cache`): `cached(namespace: str)` decorator. Cached functions must return JSON-serializable values; exceptions are not cached.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_store.py`:

```python
import pytest

from app import store
from app.data.cache import cached


def test_cache_roundtrip():
    assert store.cache_get("k") is None
    store.cache_set("k", {"a": [1, 2]})
    assert store.cache_get("k") == {"a": [1, 2]}


def test_cached_decorator_calls_underlying_once_per_args():
    calls = []

    @cached("demo")
    def f(x, as_of):
        calls.append((x, as_of))
        return {"x": x, "as_of": as_of}

    assert f(1, as_of="2026-01-02") == {"x": 1, "as_of": "2026-01-02"}
    assert f(1, as_of="2026-01-02") == {"x": 1, "as_of": "2026-01-02"}
    f(1, as_of="2026-01-03")
    assert calls == [(1, "2026-01-02"), (1, "2026-01-03")]


def test_cached_does_not_cache_exceptions():
    calls = []

    @cached("boom")
    def g():
        calls.append(1)
        raise RuntimeError("down")

    for _ in range(2):
        with pytest.raises(RuntimeError):
            g()
    assert len(calls) == 2


def test_memo_save_get_list():
    mid = store.save_memo(
        {"ticker": "AAPL", "strategy_id": "value", "as_of": "2026-06-15", "stance": "Bullish", "faithfulness": 0.9}
    )
    rec = store.get_memo(mid)
    assert rec["id"] == mid and rec["ticker"] == "AAPL" and "created_at" in rec
    rows = store.list_memos()
    assert rows[0]["id"] == mid and rows[0]["stance"] == "Bullish"
    assert store.get_memo("nope") is None


def test_holdings_replace_and_normalize():
    store.set_holdings([{"ticker": " msft ", "shares": None}, {"ticker": "aapl", "shares": 10}])
    assert store.get_holdings() == [{"ticker": "AAPL", "shares": 10.0}, {"ticker": "MSFT", "shares": None}]
    store.set_holdings([])
    assert store.get_holdings() == []


def test_strategy_upsert_keeps_order():
    store.upsert_strategy({"id": "a", "name": "A", "description": "d", "rules": ["r1"]})
    store.upsert_strategy({"id": "b", "name": "B", "description": "d", "rules": ["r2"]})
    store.upsert_strategy({"id": "a", "name": "A", "description": "d2", "rules": ["r1", "r3"]})
    rows = store.list_strategy_rows()
    assert [r["id"] for r in rows] == ["a", "b"]
    assert store.get_strategy_row("a")["rules"] == ["r1", "r3"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_store.py -q`
Expected: FAIL — `ImportError: cannot import name 'store'`

- [ ] **Step 3: Implement `backend/app/store.py`**

```python
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS memos (
    id TEXT PRIMARY KEY, ticker TEXT NOT NULL, strategy_id TEXT NOT NULL, as_of TEXT NOT NULL,
    created_at TEXT NOT NULL, stance TEXT, faithfulness REAL, record TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS holdings (ticker TEXT PRIMARY KEY, shares REAL);
CREATE TABLE IF NOT EXISTS strategies (id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL, rules TEXT NOT NULL);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = get_settings().app_db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


# --- tool cache -------------------------------------------------------------
def cache_get(key: str) -> Any | None:
    with connect() as c:
        row = c.execute("SELECT value FROM cache WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else None


def cache_set(key: str, value: Any) -> None:
    with connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO cache (key, value, created_at) VALUES (?, ?, ?)",
            (key, json.dumps(value), _now()),
        )


# --- memos ------------------------------------------------------------------
def save_memo(record: dict) -> str:
    record = dict(record)
    record.setdefault("id", uuid.uuid4().hex[:12])
    record.setdefault("created_at", _now())
    with connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO memos (id, ticker, strategy_id, as_of, created_at, stance, faithfulness, record)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record["id"], record["ticker"], record["strategy_id"], record["as_of"], record["created_at"],
                record.get("stance"), record.get("faithfulness"), json.dumps(record),
            ),
        )
    return record["id"]


def get_memo(memo_id: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT record FROM memos WHERE id = ?", (memo_id,)).fetchone()
    return json.loads(row["record"]) if row else None


def list_memos(limit: int = 50) -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT id, ticker, strategy_id, as_of, created_at, stance, faithfulness FROM memos"
            " ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


# --- holdings ---------------------------------------------------------------
def get_holdings() -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT ticker, shares FROM holdings ORDER BY ticker").fetchall()
    return [{"ticker": r["ticker"], "shares": r["shares"]} for r in rows]


def set_holdings(holdings: list[dict]) -> None:
    with connect() as c:
        c.execute("DELETE FROM holdings")
        for h in holdings:
            ticker = h["ticker"].strip().upper()
            shares = float(h["shares"]) if h.get("shares") is not None else None
            c.execute("INSERT OR REPLACE INTO holdings (ticker, shares) VALUES (?, ?)", (ticker, shares))


# --- strategies -------------------------------------------------------------
def _strategy(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "name": row["name"], "description": row["description"], "rules": json.loads(row["rules"])}


def list_strategy_rows() -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT * FROM strategies ORDER BY rowid").fetchall()
    return [_strategy(r) for r in rows]


def get_strategy_row(sid: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT * FROM strategies WHERE id = ?", (sid,)).fetchone()
    return _strategy(row) if row else None


def upsert_strategy(s: dict) -> None:
    with connect() as c:
        c.execute(
            "INSERT INTO strategies (id, name, description, rules) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET name = excluded.name, description = excluded.description,"
            " rules = excluded.rules",
            (s["id"], s["name"], s["description"], json.dumps(s["rules"])),
        )
```

- [ ] **Step 4: Implement `backend/app/data/cache.py`**

```python
import functools
import json
from typing import Callable

from .. import store


def cached(namespace: str) -> Callable:
    """Cache a tool's JSON-serializable result in SQLite, keyed by namespace + arguments.

    Exceptions propagate and are not cached, so a source outage is retried next time.
    """

    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            key = namespace + ":" + json.dumps([args, kwargs], default=str, sort_keys=True)
            hit = store.cache_get(key)
            if hit is not None:
                return hit
            value = fn(*args, **kwargs)
            store.cache_set(key, value)
            return value

        return wrapper

    return decorator
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `uv run pytest tests/test_store.py -q`
Expected: `6 passed`

- [ ] **Step 6: Commit**

```bash
git add backend/app/store.py backend/app/data/cache.py backend/tests/test_store.py
git commit -m "feat: SQLite store and tool cache"
```

---

### Task 3: Evidence store and price tool

**Files:**
- Create: `backend/app/evidence.py`, `backend/app/data/http.py`, `backend/app/data/prices.py`
- Test: `backend/tests/test_prices.py` (also covers `EvidenceStore`)

**Interfaces:**
- Produces (`app.evidence`): `Evidence(BaseModel)` with `id: str, kind: Literal["price","fundamental","news","filing"], title: str, content: str, date: str | None = None, url: str | None = None`; `EvidenceStore` with `add(ev: Evidence) -> str` (returns the final ID; appends `-2`, `-3`… on collision), `get(id) -> Evidence | None`, `has(id) -> bool`, `all() -> list[Evidence]`, `by_kind(kind) -> list[Evidence]`, `render(kinds: list[str] | None = None, ids: list[str] | None = None, max_chars: int = 800) -> str`, `to_list() -> list[dict]`.
- Produces (`app.data.http`): `get_json(url, params=None, headers=None)`, `get_text(url, headers=None) -> str`, `sec_get_json(url)`, `sec_get_text(url) -> str` (adds SEC User-Agent and throttles to < 10 req/s).
- Produces (`app.data.prices`): `_download(ticker: str, start: date, end_exclusive: date) -> list[dict]` (rows `{date, close, volume}`; eval code may call this directly for post-`as_of` returns), `get_price_history(ticker: str, as_of: str, lookback_days: int = 400) -> list[dict]` (cached), `summarize_prices(rows) -> dict | None` with keys `as_of_date, last_close, return_1m, return_3m, return_6m, return_12m, ma_50, ma_200, high_52w, pct_below_52w_high, volatility_annual`.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_prices.py`:

```python
import pytest

from app.data import prices
from app.evidence import Evidence, EvidenceStore


def test_history_never_returns_rows_after_as_of(monkeypatch):
    rows = [
        {"date": "2026-06-14", "close": 1.0, "volume": 1},
        {"date": "2026-06-15", "close": 2.0, "volume": 1},
        {"date": "2026-06-16", "close": 3.0, "volume": 1},
    ]
    monkeypatch.setattr(prices, "_download", lambda t, s, e: rows)
    out = prices.get_price_history("AAPL", "2026-06-15")
    assert [r["date"] for r in out] == ["2026-06-14", "2026-06-15"]


def test_summarize_prices():
    rows = [{"date": f"d{i:03d}", "close": 100.0 + i, "volume": 0} for i in range(300)]
    s = prices.summarize_prices(rows)
    assert s["last_close"] == 399.0
    assert s["return_1m"] == pytest.approx(399 / 378 - 1)
    assert s["ma_200"] == pytest.approx(299.5)
    assert s["pct_below_52w_high"] == 0.0
    assert s["volatility_annual"] > 0


def test_summarize_prices_too_short():
    assert prices.summarize_prices([{"date": "d", "close": 1.0, "volume": 0}]) is None


def test_evidence_store_ids_and_render():
    ev = EvidenceStore()
    assert ev.add(Evidence(id="news:0", kind="news", title="Headline", content="Body", date="2026-06-01")) == "news:0"
    assert ev.add(Evidence(id="news:0", kind="news", title="Other", content="Body2")) == "news:0-2"
    ev.add(Evidence(id="price:summary", kind="price", title="P", content="x" * 2000))
    assert ev.has("news:0-2") and not ev.has("news:9")
    assert [e.id for e in ev.by_kind("news")] == ["news:0", "news:0-2"]
    text = ev.render(kinds=["news"])
    assert "[news:0] (2026-06-01) Headline\nBody" in text and "price:summary" not in text
    assert len(ev.render(ids=["price:summary"], max_chars=100)) < 150
    assert EvidenceStore().render() == "(no evidence)"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_prices.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.evidence'`

- [ ] **Step 3: Implement `backend/app/evidence.py`**

```python
from typing import Literal

from pydantic import BaseModel

Kind = Literal["price", "fundamental", "news", "filing"]


class Evidence(BaseModel):
    id: str
    kind: Kind
    title: str
    content: str
    date: str | None = None
    url: str | None = None


class EvidenceStore:
    """Every fact an agent may cite. Agents cite IDs; the verifier checks claims against content."""

    def __init__(self) -> None:
        self._items: dict[str, Evidence] = {}

    def add(self, ev: Evidence) -> str:
        base, n, eid = ev.id, 2, ev.id
        while eid in self._items:
            eid, n = f"{base}-{n}", n + 1
        self._items[eid] = ev.model_copy(update={"id": eid})
        return eid

    def get(self, eid: str) -> Evidence | None:
        return self._items.get(eid)

    def has(self, eid: str) -> bool:
        return eid in self._items

    def all(self) -> list[Evidence]:
        return list(self._items.values())

    def by_kind(self, kind: str) -> list[Evidence]:
        return [e for e in self._items.values() if e.kind == kind]

    def render(self, kinds: list[str] | None = None, ids: list[str] | None = None, max_chars: int = 800) -> str:
        items = [
            e for e in self._items.values()
            if (kinds is None or e.kind in kinds) and (ids is None or e.id in ids)
        ]
        blocks = [
            f"[{e.id}]" + (f" ({e.date})" if e.date else "") + f" {e.title}\n{e.content[:max_chars]}" for e in items
        ]
        return "\n\n".join(blocks) or "(no evidence)"

    def to_list(self) -> list[dict]:
        return [e.model_dump() for e in self._items.values()]
```

- [ ] **Step 4: Implement `backend/app/data/http.py`**

```python
import threading
import time

import httpx

from ..config import get_settings

_sec_lock = threading.Lock()
_sec_last = 0.0


def get_json(url: str, params: dict | None = None, headers: dict | None = None):
    r = httpx.get(url, params=params, headers=headers, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.json()


def get_text(url: str, headers: dict | None = None) -> str:
    r = httpx.get(url, headers=headers, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.text


def _sec_headers() -> dict:
    return {"User-Agent": get_settings().sec_user_agent, "Accept-Encoding": "gzip, deflate"}


def _sec_throttle() -> None:
    """SEC allows 10 requests/second; stay under it across threads."""
    global _sec_last
    with _sec_lock:
        wait = 0.12 - (time.monotonic() - _sec_last)
        if wait > 0:
            time.sleep(wait)
        _sec_last = time.monotonic()


def sec_get_json(url: str):
    _sec_throttle()
    return get_json(url, headers=_sec_headers())


def sec_get_text(url: str) -> str:
    _sec_throttle()
    return get_text(url, headers=_sec_headers())
```

- [ ] **Step 5: Implement `backend/app/data/prices.py`**

```python
import math
import statistics
from datetime import date, timedelta

import yfinance as yf

from .cache import cached


def _download(ticker: str, start: date, end_exclusive: date) -> list[dict]:
    df = yf.Ticker(ticker).history(start=start.isoformat(), end=end_exclusive.isoformat(), auto_adjust=True)
    return [
        {"date": idx.date().isoformat(), "close": float(row["Close"]), "volume": int(row["Volume"])}
        for idx, row in df.iterrows()
    ]


@cached("prices")
def get_price_history(ticker: str, as_of: str, lookback_days: int = 400) -> list[dict]:
    end = date.fromisoformat(as_of)
    rows = _download(ticker, end - timedelta(days=lookback_days), end + timedelta(days=1))
    return [r for r in rows if r["date"] <= as_of]


def summarize_prices(rows: list[dict]) -> dict | None:
    if len(rows) < 2:
        return None
    closes = [r["close"] for r in rows]
    last = closes[-1]

    def ret(n: int) -> float | None:
        return last / closes[-1 - n] - 1 if len(closes) > n else None

    def ma(n: int) -> float | None:
        return sum(closes[-n:]) / n if len(closes) >= n else None

    window = closes[-253:]
    daily = [b / a - 1 for a, b in zip(window, window[1:])]
    high = max(closes[-252:])
    return {
        "as_of_date": rows[-1]["date"],
        "last_close": last,
        "return_1m": ret(21),
        "return_3m": ret(63),
        "return_6m": ret(126),
        "return_12m": ret(252),
        "ma_50": ma(50),
        "ma_200": ma(200),
        "high_52w": high,
        "pct_below_52w_high": 1 - last / high,
        "volatility_annual": statistics.pstdev(daily) * math.sqrt(252) if len(daily) > 1 else None,
    }
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `uv run pytest tests/test_prices.py -q`
Expected: `4 passed`

- [ ] **Step 7: Live sanity check (network)**

Run: `uv run python -c "from app.data import prices as p; r=p.get_price_history('AAPL','2026-06-15'); print(len(r), r[-1]); print(p.summarize_prices(r))"`
Expected: ~275 rows, last row dated on or before `2026-06-15`, a summary dict with numbers.

- [ ] **Step 8: Commit**

```bash
git add backend/app/evidence.py backend/app/data/http.py backend/app/data/prices.py backend/tests/test_prices.py
git commit -m "feat: evidence store and as_of-filtered price tool"
```

---

### Task 4: SEC EDGAR tools (ticker lookup, point-in-time fundamentals, filings)

**Files:**
- Create: `backend/app/data/edgar.py`, `backend/tests/fake_sources.py`
- Test: `backend/tests/test_edgar.py`

**Interfaces:**
- Consumes: `http.sec_get_json`, `http.sec_get_text`, `cached`
- Produces (`app.data.edgar`): `UnknownTicker(ValueError)`; `resolve_ticker(ticker: str) -> dict` (`{ticker, cik: int, name}`); `get_fundamentals(ticker: str, as_of: str) -> dict` with keys `ticker, company, cik, as_of, fiscal_year_end: str | None, filed: str | None, metrics: dict` where `metrics` may contain `revenue, revenue_prior, revenue_growth_yoy, gross_margin, gross_margin_prior, operating_margin, net_income, eps_diluted, free_cash_flow, liabilities_to_equity, dividends_per_share, dividends_per_share_prior` (values `float | None`); `list_filings(ticker: str, as_of: str, forms=("10-K","10-Q","8-K"), limit: int = 10) -> list[dict]` (`{accession, form, filed, url}`, newest first); `get_filing_text(url: str, section: str | None = None, max_chars: int = 15000) -> str`.
- Produces (`tests/fake_sources.py`): `install(monkeypatch)` that fakes SEC, Finnhub and yfinance with data that includes items **after** `2026-06-15` (for leakage tests); constants `AS_OF = "2026-06-15"`.

- [ ] **Step 1: Create shared fake data sources for tests**

`backend/tests/fake_sources.py`:

```python
"""Fake SEC / Finnhub / yfinance responses. Every source includes data dated after AS_OF
so tests can prove nothing leaks past the as-of date."""
from datetime import date, datetime, timedelta, timezone

AS_OF = "2026-06-15"

TICKERS = {
    "0": {"cik_str": 123, "ticker": "TEST", "title": "Test Corp"},
    "1": {"cik_str": 456, "ticker": "PEER", "title": "Peer Inc"},
    "2": {"cik_str": 789, "ticker": "BRK-B", "title": "Berkshire Hathaway"},
}


def _fy(start, end, val, filed, form="10-K"):
    return {"start": start, "end": end, "val": val, "form": form, "filed": filed}


FACTS = {
    "facts": {
        "us-gaap": {
            "Revenues": {"units": {"USD": [
                _fy("2024-01-01", "2024-12-31", 100.0, "2025-02-15"),
                _fy("2025-01-01", "2025-12-31", 120.0, "2026-02-15"),
                _fy("2025-10-01", "2025-12-31", 35.0, "2026-02-15"),          # quarter inside a 10-K: ignored
                _fy("2026-01-01", "2026-12-31", 999.0, "2027-02-15"),         # filed after AS_OF: must not leak
            ]}},
            "GrossProfit": {"units": {"USD": [
                _fy("2024-01-01", "2024-12-31", 40.0, "2025-02-15"),
                _fy("2025-01-01", "2025-12-31", 54.0, "2026-02-15"),
            ]}},
            "OperatingIncomeLoss": {"units": {"USD": [_fy("2025-01-01", "2025-12-31", 24.0, "2026-02-15")]}},
            "NetIncomeLoss": {"units": {"USD": [_fy("2025-01-01", "2025-12-31", 18.0, "2026-02-15")]}},
            "EarningsPerShareDiluted": {"units": {"USD/shares": [_fy("2025-01-01", "2025-12-31", 2.0, "2026-02-15")]}},
            "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
                _fy("2025-01-01", "2025-12-31", 30.0, "2026-02-15")]}},
            "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [
                _fy("2025-01-01", "2025-12-31", 10.0, "2026-02-15")]}},
            "CommonStockDividendsPerShareDeclared": {"units": {"USD/shares": [
                _fy("2024-01-01", "2024-12-31", 0.8, "2025-02-15"),
                _fy("2025-01-01", "2025-12-31", 1.0, "2026-02-15"),
            ]}},
            "Liabilities": {"units": {"USD": [
                {"end": "2025-12-31", "val": 50.0, "form": "10-K", "filed": "2026-02-15"},
                {"end": "2026-12-31", "val": 9999.0, "form": "10-K", "filed": "2027-02-15"},
            ]}},
            "StockholdersEquity": {"units": {"USD": [
                {"end": "2025-12-31", "val": 100.0, "form": "10-K", "filed": "2026-02-15"}]}},
        }
    }
}

SUBMISSIONS = {
    "filings": {
        "recent": {
            "accessionNumber": ["0001-26-000004", "0001-26-000003", "0001-26-000002", "0001-26-000001"],
            "filingDate": ["2026-07-01", "2026-05-20", "2026-05-01", "2026-02-15"],
            "form": ["8-K", "8-K", "10-Q", "10-K"],
            "primaryDocument": ["d.htm", "c.htm", "b.htm", "a.htm"],
        }
    }
}

FILING_HTML = "<html><body><p>Cover page.</p><p>Item 1A. Risk Factors: supply chain risk.</p></body></html>"


def _ts(y, m, d):
    return int(datetime(y, m, d, 12, tzinfo=timezone.utc).timestamp())


NEWS_RAW = [
    {"datetime": _ts(2026, 6, 10), "headline": "Test Corp beats estimates", "summary": "Revenue up 20%.",
     "source": "Wire", "url": "https://example.com/1"},
    {"datetime": _ts(2026, 6, 12), "headline": "Test Corp beats estimates", "summary": "Duplicate.",
     "source": "Wire", "url": "https://example.com/1b"},
    {"datetime": _ts(2026, 6, 1), "headline": "Test Corp names new CFO", "summary": "Leadership change.",
     "source": "Wire", "url": "https://example.com/2"},
    {"datetime": _ts(2026, 6, 20), "headline": "Test Corp stock soars after June 15", "summary": "Future!",
     "source": "Wire", "url": "https://example.com/future"},
]


def price_rows():
    start, rows = date(2025, 4, 1), []
    for i in range(520):  # through ~2026-09-02
        rows.append({"date": (start + timedelta(days=i)).isoformat(), "close": 100.0 + 0.1 * i, "volume": 1000})
    return rows


def fake_sec_get_json(url):
    if "company_tickers" in url:
        return TICKERS
    if "companyfacts" in url:
        return FACTS
    if "submissions" in url:
        return SUBMISSIONS
    raise AssertionError(f"unexpected SEC url {url}")


def install(monkeypatch):
    from app.data import http, prices

    monkeypatch.setattr(http, "sec_get_json", fake_sec_get_json)
    monkeypatch.setattr(http, "sec_get_text", lambda url: FILING_HTML)
    monkeypatch.setattr(http, "get_json", lambda url, params=None, headers=None: NEWS_RAW)
    monkeypatch.setattr(
        prices, "_download",
        lambda t, start, end: [r for r in price_rows() if start.isoformat() <= r["date"] < end.isoformat()],
    )
```

- [ ] **Step 2: Write the failing tests**

`backend/tests/test_edgar.py`:

```python
import pytest
from fake_sources import AS_OF, install

from app.data import edgar


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    install(monkeypatch)


def test_resolve_ticker():
    assert edgar.resolve_ticker("test") == {"ticker": "TEST", "cik": 123, "name": "Test Corp"}
    assert edgar.resolve_ticker("BRK.B")["cik"] == 789
    with pytest.raises(edgar.UnknownTicker):
        edgar.resolve_ticker("ZZZZ")


def test_fundamentals_point_in_time():
    f = edgar.get_fundamentals("TEST", AS_OF)
    m = f["metrics"]
    assert f["fiscal_year_end"] == "2025-12-31" and f["filed"] == "2026-02-15"
    assert m["revenue"] == 120.0 and m["revenue_prior"] == 100.0
    assert m["revenue_growth_yoy"] == pytest.approx(0.2)
    assert m["gross_margin"] == pytest.approx(0.45) and m["gross_margin_prior"] == pytest.approx(0.40)
    assert m["operating_margin"] == pytest.approx(0.2)
    assert m["free_cash_flow"] == pytest.approx(20.0)
    assert m["liabilities_to_equity"] == pytest.approx(0.5)  # 9999 filed in 2027 is ignored
    assert m["dividends_per_share"] == 1.0 and m["dividends_per_share_prior"] == 0.8


def test_fundamentals_earlier_as_of_sees_only_older_filings():
    f = edgar.get_fundamentals("TEST", "2025-06-01")
    m = f["metrics"]
    assert f["fiscal_year_end"] == "2024-12-31"
    assert m["revenue"] == 100.0 and m["revenue_growth_yoy"] is None
    assert m["eps_diluted"] is None and m["liabilities_to_equity"] is None


def test_fundamentals_before_any_filing():
    f = edgar.get_fundamentals("TEST", "2024-01-01")
    assert f["fiscal_year_end"] is None and f["metrics"]["revenue"] is None


def test_list_filings_excludes_future():
    out = edgar.list_filings("TEST", AS_OF)
    assert [x["filed"] for x in out] == ["2026-05-20", "2026-05-01", "2026-02-15"]
    assert out[0]["url"] == "https://www.sec.gov/Archives/edgar/data/123/000126000003/c.htm"


def test_filing_text_and_section():
    url = edgar.list_filings("TEST", AS_OF)[0]["url"]
    assert edgar.get_filing_text(url).startswith("Cover page.")
    assert edgar.get_filing_text(url, section="risk factors").startswith("Risk Factors")
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `uv run pytest tests/test_edgar.py -q`
Expected: FAIL — `ImportError: cannot import name 'edgar'`

- [ ] **Step 4: Implement `backend/app/data/edgar.py`**

```python
import re
from datetime import date

from bs4 import BeautifulSoup

from . import http
from .cache import cached

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}"

# metric -> candidate (us-gaap concept, unit) in preference order. Companies switch concepts over time.
CONCEPTS: dict[str, list[tuple[str, str]]] = {
    "revenue": [("Revenues", "USD"), ("RevenueFromContractWithCustomerExcludingAssessedTax", "USD"),
                ("SalesRevenueNet", "USD")],
    "gross_profit": [("GrossProfit", "USD")],
    "operating_income": [("OperatingIncomeLoss", "USD")],
    "net_income": [("NetIncomeLoss", "USD")],
    "eps_diluted": [("EarningsPerShareDiluted", "USD/shares")],
    "operating_cash_flow": [("NetCashProvidedByUsedInOperatingActivities", "USD")],
    "capex": [("PaymentsToAcquirePropertyPlantAndEquipment", "USD")],
    "dividends_per_share": [("CommonStockDividendsPerShareDeclared", "USD/shares"),
                            ("CommonStockDividendsPerShareCashPaid", "USD/shares")],
    "liabilities": [("Liabilities", "USD")],
    "equity": [("StockholdersEquity", "USD")],
}
INSTANT = {"liabilities", "equity"}


class UnknownTicker(ValueError):
    pass


@cached("edgar_tickers")
def _ticker_map() -> dict:
    raw = http.sec_get_json(TICKERS_URL)
    return {v["ticker"].upper(): {"cik": int(v["cik_str"]), "name": v["title"]} for v in raw.values()}


def resolve_ticker(ticker: str) -> dict:
    t = ticker.strip().upper().replace(".", "-")
    info = _ticker_map().get(t)
    if not info:
        raise UnknownTicker(f"Unknown ticker '{ticker}' (not found in SEC company list)")
    return {"ticker": t, "cik": info["cik"], "name": info["name"]}


@cached("edgar_facts")
def _facts(cik: int) -> dict[str, list[dict]]:
    """Only the concepts we use, only from 10-K filings, tagged with concept preference rank."""
    gaap = http.sec_get_json(FACTS_URL.format(cik=cik)).get("facts", {}).get("us-gaap", {})
    out: dict[str, list[dict]] = {}
    for metric, candidates in CONCEPTS.items():
        rows = []
        for rank, (concept, unit) in enumerate(candidates):
            for e in gaap.get(concept, {}).get("units", {}).get(unit, []):
                if e.get("form", "").startswith("10-K") and "filed" in e and "end" in e:
                    rows.append({"start": e.get("start"), "end": e["end"], "val": float(e["val"]),
                                 "filed": e["filed"], "rank": rank})
        out[metric] = rows
    return out


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _annual_by_end(entries: list[dict], as_of: str) -> dict[str, dict]:
    """Full-year values known on as_of: one per fiscal-year end, preferring the best concept,
    then the most recent filing on or before as_of (restatements count only once filed)."""
    ok = [e for e in entries if e["filed"] <= as_of and e.get("start") and 330 <= _days(e["start"], e["end"]) <= 400]
    by_end: dict[str, dict] = {}
    for e in sorted(ok, key=lambda e: (e["rank"], -date.fromisoformat(e["filed"]).toordinal())):
        by_end.setdefault(e["end"], e)
    return by_end


def _latest_instant(entries: list[dict], as_of: str) -> float | None:
    ok = [e for e in entries if e["filed"] <= as_of]
    if not ok:
        return None
    return max(ok, key=lambda e: (e["end"], -e["rank"], e["filed"]))["val"]


def _ratio(a: float | None, b: float | None) -> float | None:
    return a / b if a is not None and b not in (None, 0) else None


@cached("fundamentals")
def get_fundamentals(ticker: str, as_of: str) -> dict:
    info = resolve_ticker(ticker)
    facts = _facts(info["cik"])
    ann = {k: _annual_by_end(facts.get(k, []), as_of) for k in CONCEPTS if k not in INSTANT}
    ends = sorted(ann["revenue"] or ann["net_income"], reverse=True)
    cur = ends[0] if ends else None
    prior = next((e for e in ends[1:] if 330 <= _days(e, cur) <= 400), None) if cur else None

    def v(metric: str, end: str | None) -> float | None:
        return ann[metric].get(end, {}).get("val") if end else None

    rev, rev_prior = v("revenue", cur), v("revenue", prior)
    ocf, capex = v("operating_cash_flow", cur), v("capex", cur)
    src = (ann["revenue"].get(cur) or ann["net_income"].get(cur)) if cur else None
    metrics = {
        "revenue": rev,
        "revenue_prior": rev_prior,
        "revenue_growth_yoy": _ratio(rev, rev_prior) - 1 if _ratio(rev, rev_prior) is not None else None,
        "gross_margin": _ratio(v("gross_profit", cur), rev),
        "gross_margin_prior": _ratio(v("gross_profit", prior), rev_prior),
        "operating_margin": _ratio(v("operating_income", cur), rev),
        "net_income": v("net_income", cur),
        "eps_diluted": v("eps_diluted", cur),
        "free_cash_flow": ocf - capex if ocf is not None and capex is not None else None,
        "liabilities_to_equity": _ratio(
            _latest_instant(facts.get("liabilities", []), as_of), _latest_instant(facts.get("equity", []), as_of)
        ),
        "dividends_per_share": v("dividends_per_share", cur),
        "dividends_per_share_prior": v("dividends_per_share", prior),
    }
    return {
        "ticker": info["ticker"], "company": info["name"], "cik": info["cik"], "as_of": as_of,
        "fiscal_year_end": cur, "filed": src["filed"] if src else None, "metrics": metrics,
    }


@cached("filings")
def list_filings(ticker: str, as_of: str, forms: tuple = ("10-K", "10-Q", "8-K"), limit: int = 10) -> list[dict]:
    info = resolve_ticker(ticker)
    recent = http.sec_get_json(SUBMISSIONS_URL.format(cik=info["cik"]))["filings"]["recent"]
    out = []
    for acc, filed, form, doc in zip(
        recent["accessionNumber"], recent["filingDate"], recent["form"], recent["primaryDocument"]
    ):
        if form in forms and filed <= as_of:
            out.append({"accession": acc, "form": form, "filed": filed,
                        "url": ARCHIVE_URL.format(cik=info["cik"], acc=acc.replace("-", ""), doc=doc)})
        if len(out) >= limit:
            break
    return out


@cached("filing_text")
def get_filing_text(url: str, section: str | None = None, max_chars: int = 15000) -> str:
    text = BeautifulSoup(http.sec_get_text(url), "html.parser").get_text(" ")
    text = re.sub(r"\s+", " ", text).strip()
    if section:
        pos = text.lower().find(section.lower())
        if pos >= 0:
            text = text[pos:]
    return text[:max_chars]
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `uv run pytest tests/test_edgar.py -q`
Expected: `6 passed`

- [ ] **Step 6: Live sanity check (network; needs `SEC_USER_AGENT` in `.env`)**

Run: `uv run python -c "from app.data import edgar as e; import json; print(json.dumps(e.get_fundamentals('AAPL','2026-06-15'), indent=1)); print(e.list_filings('AAPL','2026-06-15')[:2])"`
Expected: Apple's FY ending late Sept 2025, revenue in the hundreds of billions, plausible margins; filings dated ≤ 2026-06-15. If revenue is `None`, print `list(_facts(320193)['revenue'][:3])` and check which revenue concept Apple uses; add it to `CONCEPTS["revenue"]`.

- [ ] **Step 7: Commit**

```bash
git add backend/app/data/edgar.py backend/tests/fake_sources.py backend/tests/test_edgar.py
git commit -m "feat: SEC EDGAR ticker lookup, point-in-time fundamentals and filings"
```

---

### Task 5: News tool and the cross-tool leakage test

**Files:**
- Create: `backend/app/data/news.py`
- Test: `backend/tests/test_news.py`, `backend/tests/test_leakage.py`

**Interfaces:**
- Consumes: `http.get_json`, `get_settings().finnhub_api_key`
- Produces (`app.data.news`): `NewsUnavailable(RuntimeError)`; `get_news(ticker: str, as_of: str, days: int = 30, limit: int = 40) -> list[dict]` with items `{date, headline, summary, source, url}`, deduplicated by headline, newest first.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_news.py`:

```python
import pytest
from fake_sources import AS_OF, install

from app.config import get_settings
from app.data import news


def test_news_filters_future_and_dedupes(monkeypatch):
    install(monkeypatch)
    items = news.get_news("TEST", AS_OF)
    assert [i["headline"] for i in items] == ["Test Corp beats estimates", "Test Corp names new CFO"]
    assert items[0]["date"] == "2026-06-10" and items[0]["url"] == "https://example.com/1"


def test_news_sends_token_in_header_not_url(monkeypatch):
    seen = {}

    def fake_get_json(url, params=None, headers=None):
        seen.update(url=url, params=params, headers=headers)
        return []

    from app.data import http
    monkeypatch.setattr(http, "get_json", fake_get_json)
    news.get_news("TEST", AS_OF, days=7)
    assert seen["headers"]["X-Finnhub-Token"] == "test-finnhub"
    assert "token" not in seen["params"] and seen["params"]["from"] == "2026-06-08"


def test_news_without_key_raises(monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(news.NewsUnavailable):
        news.get_news("TEST", AS_OF)
```

`backend/tests/test_leakage.py`:

```python
"""The most important test in the repo: no tool may return information dated after as_of."""
from fake_sources import AS_OF, install

from app.data import edgar, news, prices


def test_no_tool_returns_data_after_as_of(monkeypatch):
    install(monkeypatch)

    rows = prices.get_price_history("TEST", AS_OF)
    assert rows and max(r["date"] for r in rows) <= AS_OF

    items = news.get_news("TEST", AS_OF, days=60)
    assert items and max(i["date"] for i in items) <= AS_OF

    filings = edgar.list_filings("TEST", AS_OF)
    assert filings and max(f["filed"] for f in filings) <= AS_OF

    f = edgar.get_fundamentals("TEST", AS_OF)
    assert f["filed"] <= AS_OF and f["fiscal_year_end"] <= AS_OF
    assert f["metrics"]["revenue"] != 999.0          # the 2027 filing
    assert f["metrics"]["liabilities_to_equity"] != 99.99
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_news.py tests/test_leakage.py -q`
Expected: FAIL — `ImportError: cannot import name 'news'`

- [ ] **Step 3: Implement `backend/app/data/news.py`**

```python
from datetime import date, datetime, timedelta, timezone

from ..config import get_settings
from . import http
from .cache import cached

FINNHUB_URL = "https://finnhub.io/api/v1/company-news"


class NewsUnavailable(RuntimeError):
    pass


@cached("news")
def get_news(ticker: str, as_of: str, days: int = 30, limit: int = 40) -> list[dict]:
    key = get_settings().finnhub_api_key
    if not key:
        raise NewsUnavailable("FINNHUB_API_KEY is not set in backend/.env")
    start = date.fromisoformat(as_of) - timedelta(days=days)
    raw = http.get_json(
        FINNHUB_URL,
        params={"symbol": ticker, "from": start.isoformat(), "to": as_of},
        headers={"X-Finnhub-Token": key},
    )
    items, seen = [], set()
    for a in raw or []:
        day = datetime.fromtimestamp(a["datetime"], tz=timezone.utc).date().isoformat()
        headline = (a.get("headline") or "").strip()
        if day > as_of or not headline or headline.lower() in seen:
            continue
        seen.add(headline.lower())
        items.append({
            "date": day, "headline": headline, "summary": (a.get("summary") or "")[:600],
            "source": a.get("source", ""), "url": a.get("url", ""),
        })
    items.sort(key=lambda i: i["date"], reverse=True)
    return items[:limit]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest -q`
Expected: all tests pass (`config`, `store`, `prices`, `edgar`, `news`, `leakage`).

- [ ] **Step 5: Live sanity check (needs `FINNHUB_API_KEY`)**

Run: `uv run python -c "from app.data import news; [print(i['date'], i['headline']) for i in news.get_news('AAPL','2026-06-15')[:5]]"`
Expected: up to 5 headlines dated ≤ 2026-06-15.

- [ ] **Step 6: Commit**

```bash
git add backend/app/data/news.py backend/tests/test_news.py backend/tests/test_leakage.py
git commit -m "feat: Finnhub news tool and cross-tool leakage test"
```

---

### Task 6: LLM client (structured output, tool loop, tracing)

**Files:**
- Create: `backend/app/llm.py`
- Test: `backend/tests/test_llm.py`

**Interfaces:**
- Consumes: `get_settings()`, `estimate_cost()`
- Produces (`app.llm`):
  - `ToolSpec(name: str, description: str, input_schema: dict, fn: Callable[[dict], str])` (dataclass)
  - `Trace` with `calls: list[dict]`, `tool_calls: list[dict]`, `record(step, model, usage, latency_s)`, `totals() -> dict` (`llm_calls, input_tokens, output_tokens, cost_usd, llm_seconds, tool_calls`), `to_dict() -> dict` (`{calls, tool_calls, totals}`)
  - `LLMError(RuntimeError)`
  - `LLM` Protocol with
    - `structured(*, step: str, model: str, system: str, user: str, schema: type[T], trace: Trace, max_tokens: int = 4096) -> T`
    - `agent_loop(*, step: str, model: str, system: str, user: str, tools: list[ToolSpec], final_schema: type[T], max_tool_calls: int, trace: Trace, on_tool_call: Callable[[str, dict], None] | None = None, max_tokens: int = 4096) -> T`
  - `ParleyLLM(client=None, settings=None)` implementing `LLM`. The final answer is always delivered through a forced tool call (`submit` / `submit_memo`) whose `input_schema` is the Pydantic schema; invalid output is retried once with the validation error.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_llm.py`:

```python
from types import SimpleNamespace as NS

import pytest
from pydantic import BaseModel

from app.llm import LLMError, ParleyLLM, ToolSpec, Trace


class Answer(BaseModel):
    value: int


def tool_use(name, input, id="t1"):
    return NS(type="tool_use", id=id, name=name, input=input)


def response(*blocks, inp=100, out=20):
    return NS(content=list(blocks), usage=NS(input_tokens=inp, output_tokens=out), stop_reason="tool_use")


class FakeClient:
    def __init__(self, responses):
        self.responses, self.requests = list(responses), []
        self.messages = self

    def create(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0)


def test_structured_returns_validated_model_and_traces_cost():
    client = FakeClient([response(tool_use("submit", {"value": 7}), inp=1_000_000, out=0)])
    trace = Trace()
    out = ParleyLLM(client=client).structured(
        step="s", model="claude-haiku-4-5", system="sys", user="u", schema=Answer, trace=trace
    )
    assert out == Answer(value=7)
    req = client.requests[0]
    assert req["tool_choice"] == {"type": "tool", "name": "submit"}
    assert req["tools"][0]["input_schema"]["properties"]["value"]["type"] == "integer"
    assert trace.totals()["cost_usd"] == pytest.approx(1.0) and trace.totals()["llm_calls"] == 1


def test_structured_retries_once_with_validation_error():
    client = FakeClient([response(tool_use("submit", {"value": "x"})), response(tool_use("submit", {"value": 3}))])
    out = ParleyLLM(client=client).structured(step="s", model="m", system="", user="u", schema=Answer, trace=Trace())
    assert out.value == 3
    retry_msg = client.requests[1]["messages"][-1]["content"][0]
    assert retry_msg["type"] == "tool_result" and retry_msg["is_error"] is True


def test_structured_gives_up_after_second_failure():
    client = FakeClient([response(tool_use("submit", {})), response(tool_use("submit", {}))])
    with pytest.raises(LLMError):
        ParleyLLM(client=client).structured(step="s", model="m", system="", user="u", schema=Answer, trace=Trace())


def test_agent_loop_enforces_tool_budget():
    calls = []
    lookup = ToolSpec("lookup", "look something up", {"type": "object", "properties": {"q": {"type": "string"}}},
                      lambda args: calls.append(args) or "result text")
    client = FakeClient([
        response(tool_use("lookup", {"q": "a"}, id="a1")),
        response(tool_use("lookup", {"q": "b"}, id="a2")),       # over budget: not executed
        response(tool_use("submit_memo", {"value": 5}, id="a3")),
    ])
    seen, trace = [], Trace()
    out = ParleyLLM(client=client).agent_loop(
        step="lead", model="m", system="", user="u", tools=[lookup], final_schema=Answer,
        max_tool_calls=1, trace=trace, on_tool_call=lambda n, a: seen.append(n),
    )
    assert out.value == 5
    assert calls == [{"q": "a"}] and seen == ["lookup"]
    assert client.requests[0]["tool_choice"] == {"type": "any"}
    assert client.requests[1]["tool_choice"] == {"type": "tool", "name": "submit_memo"}
    assert [t["name"] for t in client.requests[1]["tools"]] == ["submit_memo"]
    budget_msg = client.requests[2]["messages"][-1]["content"][0]["content"]
    assert "budget" in budget_msg.lower()
    assert trace.totals()["tool_calls"] == 1


def test_agent_loop_reports_tool_errors_to_model():
    boom = ToolSpec("boom", "fails", {"type": "object", "properties": {}}, lambda a: 1 / 0)
    client = FakeClient([response(tool_use("boom", {}, id="b1")), response(tool_use("submit_memo", {"value": 1}))])
    ParleyLLM(client=client).agent_loop(step="lead", model="m", system="", user="u", tools=[boom],
                                         final_schema=Answer, max_tool_calls=3, trace=Trace())
    assert "Tool error: ZeroDivisionError" in client.requests[1]["messages"][-1]["content"][0]["content"]


def test_missing_key_raises(monkeypatch):
    monkeypatch.setenv("PARLEY_API_KEY", "")
    from app.config import get_settings
    get_settings.cache_clear()
    with pytest.raises(LLMError):
        ParleyLLM()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_llm.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.llm'`

- [ ] **Step 3: Implement `backend/app/llm.py`**

```python
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from .config import Settings, estimate_cost, get_settings

T = TypeVar("T", bound=BaseModel)


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict
    fn: Callable[[dict], str]


@dataclass
class Trace:
    calls: list[dict] = field(default_factory=list)
    tool_calls: list[dict] = field(default_factory=list)

    def record(self, step: str, model: str, usage: Any, latency_s: float) -> None:
        tin, tout = int(usage.input_tokens), int(usage.output_tokens)
        self.calls.append({
            "step": step, "model": model, "input_tokens": tin, "output_tokens": tout,
            "latency_s": round(latency_s, 2), "cost_usd": estimate_cost(model, tin, tout),
        })

    def totals(self) -> dict:
        return {
            "llm_calls": len(self.calls),
            "input_tokens": sum(c["input_tokens"] for c in self.calls),
            "output_tokens": sum(c["output_tokens"] for c in self.calls),
            "cost_usd": round(sum(c["cost_usd"] for c in self.calls), 5),
            "llm_seconds": round(sum(c["latency_s"] for c in self.calls), 2),
            "tool_calls": len(self.tool_calls),
        }

    def to_dict(self) -> dict:
        return {"calls": self.calls, "tool_calls": self.tool_calls, "totals": self.totals()}


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    def structured(self, *, step: str, model: str, system: str, user: str, schema: type[T], trace: Trace,
                   max_tokens: int = 4096) -> T: ...

    def agent_loop(self, *, step: str, model: str, system: str, user: str, tools: list[ToolSpec],
                   final_schema: type[T], max_tool_calls: int, trace: Trace,
                   on_tool_call: Callable[[str, dict], None] | None = None, max_tokens: int = 4096) -> T: ...


def _submit_tool(schema: type[BaseModel], name: str) -> dict:
    return {
        "name": name,
        "description": f"Submit your final answer as a {schema.__name__} object.",
        "input_schema": schema.model_json_schema(),
    }


class ParleyLLM:
    """Claude via the MIT Parley gateway (Anthropic-compatible API)."""

    def __init__(self, client: Any = None, settings: Settings | None = None) -> None:
        if client is None:
            s = settings or get_settings()
            if not s.parley_api_key:
                raise LLMError("PARLEY_API_KEY is not set. Add it to backend/.env.")
            client = anthropic.Anthropic(
                api_key=s.parley_api_key, base_url=s.parley_base_url, max_retries=3, timeout=90.0
            )
        self.client = client

    def _create(self, step: str, trace: Trace, **kwargs):
        t0 = time.monotonic()
        resp = self.client.messages.create(**kwargs)
        trace.record(step, kwargs["model"], resp.usage, time.monotonic() - t0)
        return resp

    def structured(self, *, step, model, system, user, schema, trace, max_tokens=4096):
        tool = _submit_tool(schema, "submit")
        messages: list[dict] = [{"role": "user", "content": user}]
        error = ""
        for _attempt in range(2):
            resp = self._create(step, trace, model=model, system=system, max_tokens=max_tokens,
                                messages=messages, tools=[tool], tool_choice={"type": "tool", "name": "submit"})
            block = next((b for b in resp.content if b.type == "tool_use" and b.name == "submit"), None)
            if block is not None:
                try:
                    return schema.model_validate(block.input)
                except ValidationError as exc:
                    error = str(exc)
                feedback = {"type": "tool_result", "tool_use_id": block.id, "is_error": True,
                            "content": f"Invalid input: {error}. Call submit again with corrected input."}
            else:
                error = "model did not call submit"
                feedback = {"type": "text", "text": "You must call the submit tool."}
            messages = [*messages, {"role": "assistant", "content": resp.content},
                        {"role": "user", "content": [feedback]}]
        raise LLMError(f"{step}: output failed validation after retry: {error}")

    def agent_loop(self, *, step, model, system, user, tools, final_schema, max_tool_calls, trace,
                   on_tool_call=None, max_tokens=4096):
        submit = _submit_tool(final_schema, "submit_memo")
        defs = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]
        by_name = {t.name: t for t in tools}
        messages: list[dict] = [{"role": "user", "content": user}]
        used, retried = 0, False
        for _turn in range(max_tool_calls + 4):
            can_use_tools = used < max_tool_calls
            resp = self._create(
                step, trace, model=model, system=system, max_tokens=max_tokens, messages=messages,
                tools=[*defs, submit] if can_use_tools else [submit],
                tool_choice={"type": "any"} if can_use_tools else {"type": "tool", "name": "submit_memo"},
            )
            uses = [b for b in resp.content if b.type == "tool_use"]
            final = next((b for b in uses if b.name == "submit_memo"), None)
            results: list[dict] = []
            if final is not None:
                try:
                    return final_schema.model_validate(final.input)
                except ValidationError as exc:
                    if retried:
                        raise LLMError(f"{step}: final answer failed validation after retry: {exc}") from exc
                    retried = True
                    for b in uses:
                        msg = (f"Invalid input: {exc}. Call submit_memo again with corrected input."
                               if b is final else "Not executed.")
                        results.append({"type": "tool_result", "tool_use_id": b.id, "is_error": True, "content": msg})
            else:
                for b in uses:
                    if b.name not in by_name:
                        out = f"Unknown tool '{b.name}'."
                    elif used >= max_tool_calls:
                        out = "Tool budget exhausted. Call submit_memo now."
                    else:
                        used += 1
                        args = dict(b.input)
                        try:
                            out = by_name[b.name].fn(args)
                        except Exception as exc:  # report to the model, keep going
                            out = f"Tool error: {type(exc).__name__}: {exc}"
                        trace.tool_calls.append({"step": step, "tool": b.name, "input": args, "output_chars": len(out)})
                        if on_tool_call:
                            on_tool_call(b.name, args)
                    results.append({"type": "tool_result", "tool_use_id": b.id, "content": out[:12000]})
                if not uses:
                    results.append({"type": "text", "text": "Call a research tool or submit_memo."})
            messages = [*messages, {"role": "assistant", "content": resp.content}, {"role": "user", "content": results}]
        raise LLMError(f"{step}: agent loop did not finish")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_llm.py -q`
Expected: `6 passed`

- [ ] **Step 5: Live check against Parley**

Run:
```bash
uv run python -c "
from pydantic import BaseModel
from app.llm import ParleyLLM, Trace
from app.config import get_settings
class Capital(BaseModel):
    city: str
t = Trace()
print(ParleyLLM().structured(step='smoke', model=get_settings().fast_model, system='Answer briefly.', user='Capital of France?', schema=Capital, trace=t), t.totals())"
```
Expected: `city='Paris'` and a totals dict with 1 call. If Parley rejects `tool_choice` or `tools`, stop and report the error. The design depends on forced tool calls.

- [ ] **Step 6: Commit**

```bash
git add backend/app/llm.py backend/tests/test_llm.py
git commit -m "feat: Parley LLM client with structured output, tool loop and tracing"
```

---

### Task 7: Agent schemas, test fakes and sentiment scorer

**Files:**
- Create: `backend/app/agents/schemas.py`, `backend/app/agents/sentiment.py`, `backend/tests/fakes.py`
- Test: `backend/tests/test_sentiment.py`

**Interfaces:**
- Produces (`app.agents.schemas`): `Stance = Literal["Bullish","Neutral","Bearish"]`; `Claim(text: str, evidence_ids: list[str])`; `RuleCheck(rule: str, result: Literal["pass","fail","unknown"], evidence_ids: list[str] = [])`; `AnalystReport(summary: str, claims: list[Claim], signal: int (clamped −2..2), insufficient_data: bool = False, rules: list[RuleCheck] = [])`; `Memo(stance: Stance, confidence: float (clamped 0..1), thesis: str, bull_case: str, bear_case: str, risks: list[str], strategy_fit_summary: str, claims: list[Claim])`; `ClaimVerdict(index: int, verdict: Literal["supported","partially","unsupported"], reason: str)`; `Verification(verdicts: list[ClaimVerdict])`; `SentimentItem(id: str, score: float (clamped −1..1), relevance: float (clamped 0..1), reason: str)`; `SentimentBatch(items: list[SentimentItem])`; `FlaggedHolding(ticker: str, reason: str)`; `PortfolioSummary(summary: str, flagged: list[FlaggedHolding])`.
- Produces (`app.agents.sentiment`): `score_texts(llm, items: list[tuple[str, str]], *, model: str, trace: Trace, subject: str | None = None, batch_size: int = 20) -> dict[str, SentimentItem]`; `sentiment_trend(news: list[Evidence], scores: dict[str, SentimentItem]) -> list[dict]` (`{date, score, n}`, relevance ≥ 0.3 only); `weighted_mean(scores) -> float | None`.
- Produces (`tests/fakes.py`): `FakeLLM(responders: dict[str, Callable[[str], BaseModel]], tool_script=())` implementing the `LLM` protocol (responders keyed by schema class name; `agent_loop` executes `tool_script` entries `(tool_name, args)` up to the budget); `default_responders() -> dict`.

- [ ] **Step 1: Implement the schemas (pure data, tested through later tests)**

`backend/app/agents/schemas.py`:

```python
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Stance = Literal["Bullish", "Neutral", "Bearish"]


class Claim(BaseModel):
    text: str = Field(description="One factual or analytical statement.")
    evidence_ids: list[str] = Field(description="IDs of the evidence items supporting it, e.g. ['news:3', 'fund:revenue'].")


class RuleCheck(BaseModel):
    rule: str
    result: Literal["pass", "fail", "unknown"]
    evidence_ids: list[str] = Field(default_factory=list)


class AnalystReport(BaseModel):
    summary: str = Field(description="3-6 sentence assessment.")
    claims: list[Claim]
    signal: int = Field(description="-2 strongly negative, -1 negative, 0 neutral/mixed, 1 positive, 2 strongly positive.")
    insufficient_data: bool = False
    rules: list[RuleCheck] = Field(default_factory=list, description="Strategy-fit analyst only: one entry per rule.")

    @field_validator("signal")
    @classmethod
    def _clamp(cls, v: int) -> int:
        return max(-2, min(2, v))


class Memo(BaseModel):
    stance: Stance
    confidence: float = Field(description="0-1: strength and agreement of the evidence.")
    thesis: str = Field(description="2-4 sentence core view.")
    bull_case: str
    bear_case: str
    risks: list[str]
    strategy_fit_summary: str
    claims: list[Claim] = Field(description="6-12 claims covering every factual statement in the memo.")

    @field_validator("confidence")
    @classmethod
    def _clamp(cls, v: float) -> float:
        return max(0.0, min(1.0, v))


class ClaimVerdict(BaseModel):
    index: int
    verdict: Literal["supported", "partially", "unsupported"]
    reason: str


class Verification(BaseModel):
    verdicts: list[ClaimVerdict]


class SentimentItem(BaseModel):
    id: str
    score: float = Field(description="-1 clearly negative for shareholders … +1 clearly positive.")
    relevance: float = Field(description="0 not about this company … 1 directly about it.")
    reason: str

    @field_validator("score")
    @classmethod
    def _clamp_score(cls, v: float) -> float:
        return max(-1.0, min(1.0, v))

    @field_validator("relevance")
    @classmethod
    def _clamp_rel(cls, v: float) -> float:
        return max(0.0, min(1.0, v))


class SentimentBatch(BaseModel):
    items: list[SentimentItem]


class FlaggedHolding(BaseModel):
    ticker: str
    reason: str


class PortfolioSummary(BaseModel):
    summary: str
    flagged: list[FlaggedHolding]
```

- [ ] **Step 2: Create the test fakes**

`backend/tests/fakes.py`:

```python
import re

from app.agents.schemas import (AnalystReport, Claim, ClaimVerdict, FlaggedHolding, Memo, PortfolioSummary,
                                RuleCheck, SentimentBatch, SentimentItem, Verification)


class FakeLLM:
    """Implements the app.llm.LLM protocol without network calls."""

    def __init__(self, responders, tool_script=()):
        self.responders = responders
        self.tool_script = list(tool_script)
        self.calls = []

    def structured(self, *, step, model, system, user, schema, trace, max_tokens=4096):
        self.calls.append({"step": step, "model": model, "system": system, "user": user})
        return self.responders[schema.__name__](user)

    def agent_loop(self, *, step, model, system, user, tools, final_schema, max_tool_calls, trace,
                   on_tool_call=None, max_tokens=4096):
        self.calls.append({"step": step, "model": model, "system": system, "user": user,
                           "tools": [t.name for t in tools]})
        by_name = {t.name: t for t in tools}
        for name, args in self.tool_script[:max_tool_calls]:
            out = by_name[name].fn(args)
            trace.tool_calls.append({"step": step, "tool": name, "input": args, "output_chars": len(out)})
            if on_tool_call:
                on_tool_call(name, args)
        return self.responders[final_schema.__name__](user)


def sentiment_responder(user):
    ids = re.findall(r"^\[([^\]]+)\]", user, flags=re.M)
    return SentimentBatch(items=[SentimentItem(id=i, score=0.5, relevance=1.0, reason="positive") for i in ids])


def default_responders():
    return {
        "SentimentBatch": sentiment_responder,
        "AnalystReport": lambda user: AnalystReport(
            summary="Solid.", signal=1,
            claims=[Claim(text="Price trend is up.", evidence_ids=["price:summary", "bogus:1"])],
            rules=[RuleCheck(rule="P/E below 20", result="pass", evidence_ids=["fund:pe_ratio"])],
        ),
        "Memo": lambda user: Memo(
            stance="Bullish", confidence=0.8, thesis="Growing business.", bull_case="Growth.",
            bear_case="Valuation.", risks=["Competition"], strategy_fit_summary="Fits.",
            claims=[Claim(text="Revenue grew 20% year over year.", evidence_ids=["fund:revenue_growth_yoy"]),
                    Claim(text="An unsourced statement.", evidence_ids=[])],
        ),
        "Verification": lambda user: Verification(
            verdicts=[ClaimVerdict(index=i, verdict="supported", reason="ok") for i in range(2)]
        ),
        "PortfolioSummary": lambda user: PortfolioSummary(
            summary="Two holdings reviewed.", flagged=[FlaggedHolding(ticker="TEST", reason="Low reliability")]
        ),
    }
```

- [ ] **Step 3: Write the failing sentiment tests**

`backend/tests/test_sentiment.py`:

```python
import pytest
from fakes import FakeLLM, sentiment_responder

from app.agents.schemas import SentimentItem
from app.agents.sentiment import score_texts, sentiment_trend, weighted_mean
from app.evidence import Evidence
from app.llm import Trace


def test_score_texts_batches_and_keeps_only_requested_ids():
    llm = FakeLLM({"SentimentBatch": sentiment_responder})
    items = [(f"news:{i}", f"headline {i}") for i in range(25)]
    out = score_texts(llm, items, model="fast", trace=Trace(), subject="Test Corp (TEST)")
    assert len(llm.calls) == 2 and set(out) == {f"news:{i}" for i in range(25)}
    assert "Test Corp (TEST)" in llm.calls[0]["user"] and "[news:0] headline 0" in llm.calls[0]["user"]


def test_trend_and_weighted_mean():
    news = [Evidence(id="a", kind="news", title="t", content="c", date="2026-06-01"),
            Evidence(id="b", kind="news", title="t", content="c", date="2026-06-01"),
            Evidence(id="c", kind="news", title="t", content="c", date="2026-06-02")]
    scores = {"a": SentimentItem(id="a", score=1.0, relevance=1.0, reason=""),
              "b": SentimentItem(id="b", score=0.0, relevance=1.0, reason=""),
              "c": SentimentItem(id="c", score=-1.0, relevance=0.1, reason="")}  # low relevance: not in trend
    assert sentiment_trend(news, scores) == [{"date": "2026-06-01", "score": 0.5, "n": 2}]
    assert weighted_mean(scores) == pytest.approx((1.0 + 0.0 - 0.1) / 2.1, abs=1e-3)
    assert weighted_mean({}) is None


def test_scores_are_clamped():
    assert SentimentItem(id="x", score=3, relevance=-1, reason="").model_dump() == \
        {"id": "x", "score": 1.0, "relevance": 0.0, "reason": ""}
```

- [ ] **Step 4: Run tests to verify they fail**

Run: `uv run pytest tests/test_sentiment.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.agents.sentiment'`

- [ ] **Step 5: Implement `backend/app/agents/sentiment.py`**

```python
from collections import defaultdict
from statistics import mean

from ..evidence import Evidence
from ..llm import LLM, Trace
from .schemas import SentimentBatch, SentimentItem

SYSTEM = """You rate financial news sentiment for a company's shareholders.
For each item return:
- score: -1 (clearly negative for the stock) to +1 (clearly positive); 0 = neutral or mixed.
- relevance: 0 (not about this company) to 1 (directly and mainly about this company).
- reason: at most 15 words.
Return exactly one entry per input item, reusing the item's id exactly."""


def score_texts(llm: LLM, items: list[tuple[str, str]], *, model: str, trace: Trace,
                subject: str | None = None, batch_size: int = 20) -> dict[str, SentimentItem]:
    about = (f"The company is {subject}." if subject
             else "These are standalone financial sentences; rate each one's sentiment and set relevance to 1.")
    out: dict[str, SentimentItem] = {}
    for i in range(0, len(items), batch_size):
        batch = dict(items[i:i + batch_size])
        listing = "\n".join(f"[{iid}] {text}" for iid, text in batch.items())
        res = llm.structured(step="sentiment", model=model, system=SYSTEM,
                             user=f"{about}\n\nItems:\n{listing}", schema=SentimentBatch, trace=trace)
        for item in res.items:
            if item.id in batch:
                out[item.id] = item
    return out


def sentiment_trend(news: list[Evidence], scores: dict[str, SentimentItem]) -> list[dict]:
    by_day: dict[str, list[float]] = defaultdict(list)
    for ev in news:
        s = scores.get(ev.id)
        if s and ev.date and s.relevance >= 0.3:
            by_day[ev.date].append(s.score)
    return [{"date": d, "score": round(mean(v), 3), "n": len(v)} for d, v in sorted(by_day.items())]


def weighted_mean(scores: dict[str, SentimentItem]) -> float | None:
    weight = sum(s.relevance for s in scores.values())
    if weight <= 0:
        return None
    return round(sum(s.score * s.relevance for s in scores.values()) / weight, 3)
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `uv run pytest tests/test_sentiment.py -q`
Expected: `3 passed`

- [ ] **Step 7: Commit**

```bash
git add backend/app/agents/schemas.py backend/app/agents/sentiment.py backend/tests/fakes.py backend/tests/test_sentiment.py
git commit -m "feat: agent schemas, LLM test fake and news sentiment scorer"
```

---

### Task 8: Gather step, strategies and the three analysts

**Files:**
- Create: `backend/app/agents/gather.py`, `backend/app/strategies.py`, `backend/app/agents/analysts.py`
- Test: `backend/tests/test_gather.py`, `backend/tests/test_analysts.py`

**Interfaces:**
- Consumes: `prices.get_price_history/summarize_prices`, `edgar.resolve_ticker/get_fundamentals/list_filings`, `news.get_news`, `EvidenceStore`, `store` strategy functions, `AnalystReport`.
- Produces (`app.agents.gather`): `GatherResult(ticker, company, cik, as_of, prices: list[dict], price_summary: dict | None, spy_summary: dict | None, fundamentals: dict | None, filings: dict[str, str], gaps: list[str])` where `filings` maps evidence ID → URL; `gather(ticker: str, as_of: str, evidence: EvidenceStore) -> GatherResult` (raises `UnknownTicker`; every other failure becomes a `gaps` entry); `format_fundamentals(f: dict) -> list[tuple[str, str]]`. Evidence IDs: `price:summary`, `price:spy`, `fund:<metric>` (includes derived `fund:pe_ratio`, `fund:dividend_yield`), `news:<n>`, `filing:<FORM>-<YYYY-MM-DD>`.
- Produces (`app.strategies`): `PRESETS`, `list_strategies() -> list[dict]`, `get_strategy(sid) -> dict | None`, `update_strategy(sid, rules: list[str], description: str | None = None) -> dict | None`.
- Produces (`app.agents.analysts`): `ANALYST_KEYS = ("news", "fundamentals", "strategy")`, `TITLES: dict[str, str]`, `AnalystContext(ticker, company, as_of, evidence, sentiment_note: str, strategy: dict)`, `run_analyst(llm, key, ctx, *, model, trace) -> AnalystReport` (drops evidence IDs that don't exist; clears `rules` except for `strategy`).

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_gather.py`:

```python
import pytest
from fake_sources import AS_OF, install

from app.agents.gather import gather
from app.config import get_settings
from app.data.edgar import UnknownTicker
from app.evidence import EvidenceStore


def test_gather_builds_citable_evidence(monkeypatch):
    install(monkeypatch)
    ev = EvidenceStore()
    g = gather("TEST", AS_OF, ev)
    assert g.company == "Test Corp" and g.gaps == []
    ids = {e.id for e in ev.all()}
    assert {"price:summary", "price:spy", "fund:revenue", "fund:revenue_growth_yoy", "fund:pe_ratio",
            "news:0", "news:1", "filing:8-K-2026-05-20", "filing:10-K-2026-02-15"} <= ids
    assert g.filings["filing:8-K-2026-05-20"].endswith("/c.htm")
    pe = ev.get("fund:pe_ratio").content
    assert pe.startswith("P/E ratio") and "10-K filed 2026-02-15" in pe
    assert max(e.date for e in ev.all() if e.date) <= AS_OF


def test_gather_records_gaps_instead_of_failing(monkeypatch):
    install(monkeypatch)
    monkeypatch.setenv("FINNHUB_API_KEY", "")
    get_settings.cache_clear()
    g = gather("TEST", AS_OF, EvidenceStore())
    assert any(gap.startswith("news") for gap in g.gaps)


def test_gather_unknown_ticker(monkeypatch):
    install(monkeypatch)
    with pytest.raises(UnknownTicker):
        gather("NOPE", AS_OF, EvidenceStore())
```

`backend/tests/test_analysts.py`:

```python
from fake_sources import AS_OF, install
from fakes import FakeLLM, default_responders

from app.agents.analysts import AnalystContext, run_analyst
from app.agents.gather import gather
from app.evidence import EvidenceStore
from app.llm import Trace
from app.strategies import get_strategy, list_strategies, update_strategy


def _ctx(monkeypatch):
    install(monkeypatch)
    ev = EvidenceStore()
    gather("TEST", AS_OF, ev)
    return AnalystContext(ticker="TEST", company="Test Corp", as_of=AS_OF, evidence=ev,
                          sentiment_note="Weighted mean 0.5 over 2 items.", strategy=get_strategy("value"))


def test_strategies_seeded_and_editable():
    assert [s["id"] for s in list_strategies()] == ["value", "growth", "momentum", "dividend"]
    updated = update_strategy("value", ["P/E below 15", "  "])
    assert updated["rules"] == ["P/E below 15"] and get_strategy("value")["rules"] == ["P/E below 15"]
    assert update_strategy("nope", ["x"]) is None


def test_strategy_analyst_prompt_and_cleanup(monkeypatch):
    llm = FakeLLM(default_responders())
    report = run_analyst(llm, "strategy", _ctx(monkeypatch), model="fast", trace=Trace())
    user = llm.calls[0]["user"]
    assert "P/E ratio" in user and "[news:0]" in user and "Rules:" in user and AS_OF in llm.calls[0]["system"]
    assert report.claims[0].evidence_ids == ["price:summary"]          # bogus:1 dropped
    assert report.rules[0].evidence_ids == ["fund:pe_ratio"]


def test_news_analyst_sees_only_news_and_has_no_rules(monkeypatch):
    llm = FakeLLM(default_responders())
    report = run_analyst(llm, "news", _ctx(monkeypatch), model="fast", trace=Trace())
    user = llm.calls[0]["user"]
    assert "[news:0]" in user and "[fund:revenue]" not in user and "Weighted mean 0.5" in user
    assert report.rules == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_gather.py tests/test_analysts.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.agents.gather'`

- [ ] **Step 3: Implement `backend/app/agents/gather.py`**

```python
from dataclasses import dataclass, field

from ..data import edgar, news, prices
from ..evidence import Evidence, EvidenceStore


@dataclass
class GatherResult:
    ticker: str
    company: str
    cik: int
    as_of: str
    prices: list[dict] = field(default_factory=list)
    price_summary: dict | None = None
    spy_summary: dict | None = None
    fundamentals: dict | None = None
    filings: dict[str, str] = field(default_factory=dict)
    gaps: list[str] = field(default_factory=list)


def _pct(x):
    return "n/a" if x is None else f"{x * 100:.1f}%"


def _num(x):
    return "n/a" if x is None else f"{x:.2f}"


def _money(x):
    if x is None:
        return "n/a"
    for unit, div in (("T", 1e12), ("B", 1e9), ("M", 1e6)):
        if abs(x) >= div:
            return f"${x / div:.2f}{unit}"
    return f"${x:,.2f}"


METRIC_LABELS = {
    "revenue": ("Revenue", _money),
    "revenue_growth_yoy": ("Revenue growth year over year", _pct),
    "gross_margin": ("Gross margin", _pct),
    "gross_margin_prior": ("Gross margin, prior fiscal year", _pct),
    "operating_margin": ("Operating margin", _pct),
    "net_income": ("Net income", _money),
    "eps_diluted": ("Diluted EPS", _num),
    "free_cash_flow": ("Free cash flow (operating cash flow minus capex)", _money),
    "liabilities_to_equity": ("Total liabilities to shareholders' equity", _num),
    "dividends_per_share": ("Dividends per share", _num),
    "dividends_per_share_prior": ("Dividends per share, prior fiscal year", _num),
    "pe_ratio": ("P/E ratio (last close / diluted EPS)", _num),
    "dividend_yield": ("Dividend yield (dividends per share / last close)", _pct),
}


def format_fundamentals(f: dict) -> list[tuple[str, str]]:
    src = f"fiscal year ending {f['fiscal_year_end']}, 10-K filed {f['filed']}"
    lines = []
    for key, (label, fmt) in METRIC_LABELS.items():
        value = f["metrics"].get(key)
        if value is not None:
            lines.append((key, f"{label}: {fmt(value)} ({src})"))
    return lines


def _price_text(s: dict, label: str) -> str:
    return (
        f"{label} as of {s['as_of_date']}: last close {s['last_close']:.2f}; returns 1m {_pct(s['return_1m'])}, "
        f"3m {_pct(s['return_3m'])}, 6m {_pct(s['return_6m'])}, 12m {_pct(s['return_12m'])}; "
        f"50-day average {_num(s['ma_50'])}, 200-day average {_num(s['ma_200'])}; 52-week high "
        f"{s['high_52w']:.2f} ({_pct(s['pct_below_52w_high'])} below it); annualized volatility "
        f"{_pct(s['volatility_annual'])}."
    )


def gather(ticker: str, as_of: str, evidence: EvidenceStore) -> GatherResult:
    info = edgar.resolve_ticker(ticker)  # UnknownTicker propagates
    g = GatherResult(ticker=info["ticker"], company=info["name"], cik=info["cik"], as_of=as_of)

    try:
        g.prices = prices.get_price_history(g.ticker, as_of)
        g.price_summary = prices.summarize_prices(g.prices)
        if g.price_summary is None:
            g.gaps.append("prices (no data)")
    except Exception as exc:
        g.gaps.append(f"prices ({type(exc).__name__})")
    if g.price_summary:
        evidence.add(Evidence(id="price:summary", kind="price", title=f"{g.ticker} price summary",
                              content=_price_text(g.price_summary, g.ticker), date=g.price_summary["as_of_date"]))

    try:
        g.spy_summary = prices.summarize_prices(prices.get_price_history("SPY", as_of))
        if g.spy_summary:
            evidence.add(Evidence(id="price:spy", kind="price", title="SPY (S&P 500 ETF) price summary",
                                  content=_price_text(g.spy_summary, "SPY"), date=g.spy_summary["as_of_date"]))
    except Exception:
        pass  # benchmark is nice-to-have

    try:
        g.fundamentals = edgar.get_fundamentals(g.ticker, as_of)
        if not g.fundamentals.get("fiscal_year_end"):
            g.gaps.append("fundamentals (no annual 10-K data filed before as-of date)")
    except Exception as exc:
        g.gaps.append(f"fundamentals ({type(exc).__name__})")
    if g.fundamentals and g.fundamentals.get("fiscal_year_end"):
        m = g.fundamentals["metrics"]
        if g.price_summary:
            last = g.price_summary["last_close"]
            eps, dps = m.get("eps_diluted"), m.get("dividends_per_share")
            m["pe_ratio"] = last / eps if eps and eps > 0 else None
            m["dividend_yield"] = dps / last if dps else None
        for key, line in format_fundamentals(g.fundamentals):
            evidence.add(Evidence(id=f"fund:{key}", kind="fundamental", title=line.split(":")[0],
                                  content=line, date=g.fundamentals["filed"]))

    try:
        items = news.get_news(g.ticker, as_of)
        for i, item in enumerate(items):
            evidence.add(Evidence(id=f"news:{i}", kind="news", title=item["headline"],
                                  content=item["summary"] or item["headline"], date=item["date"], url=item["url"]))
        if not items:
            g.gaps.append("news (no articles in the last 30 days)")
    except Exception as exc:
        g.gaps.append(f"news ({type(exc).__name__}: {exc})")

    try:
        for f in edgar.list_filings(g.ticker, as_of):
            eid = evidence.add(Evidence(
                id=f"filing:{f['form']}-{f['filed']}", kind="filing", title=f"Form {f['form']} filed {f['filed']}",
                content=f"Form {f['form']} filed {f['filed']}. Text not read yet (lead analyst can open it).",
                date=f["filed"], url=f["url"]))
            g.filings[eid] = f["url"]
    except Exception as exc:
        g.gaps.append(f"filings ({type(exc).__name__})")

    return g
```

- [ ] **Step 4: Implement `backend/app/strategies.py`**

```python
from . import store

# Plain-English rules. Thresholds are deliberately simple proxies (see spec §4).
PRESETS = [
    {"id": "value", "name": "Value", "description": "Solid businesses priced below what they are worth.",
     "rules": ["P/E ratio below 20 (proxy for the market median)",
               "Positive free cash flow in the latest fiscal year",
               "Total liabilities-to-equity below 1.5 (proxy for debt/equity below 1)",
               "Price more than 15% below its 52-week high"]},
    {"id": "growth", "name": "Growth", "description": "Companies growing revenue quickly with improving economics.",
     "rules": ["Revenue growth year over year above 15%",
               "Gross margin higher than the prior fiscal year",
               "News sentiment positive on balance (relevance-weighted mean above 0)"]},
    {"id": "momentum", "name": "Momentum", "description": "Stocks already in a strong uptrend.",
     "rules": ["Price above its 200-day moving average",
               "6-month return above SPY's 6-month return",
               "News sentiment trend not negative"]},
    {"id": "dividend", "name": "Dividend", "description": "Reliable, well-covered income.",
     "rules": ["Dividend yield above 2.5%",
               "Diluted EPS exceeds dividends per share (payout covered by earnings)",
               "Dividends per share not cut versus the prior fiscal year"]},
]


def _ensure_seeded() -> None:
    if not store.list_strategy_rows():
        for preset in PRESETS:
            store.upsert_strategy(preset)


def list_strategies() -> list[dict]:
    _ensure_seeded()
    return store.list_strategy_rows()


def get_strategy(sid: str) -> dict | None:
    _ensure_seeded()
    return store.get_strategy_row(sid)


def update_strategy(sid: str, rules: list[str], description: str | None = None) -> dict | None:
    s = get_strategy(sid)
    if s is None:
        return None
    s["rules"] = [r.strip() for r in rules if r.strip()]
    if description is not None:
        s["description"] = description
    store.upsert_strategy(s)
    return s
```

- [ ] **Step 5: Implement `backend/app/agents/analysts.py`**

```python
from dataclasses import dataclass

from ..evidence import EvidenceStore
from ..llm import LLM, Trace
from .schemas import AnalystReport

ANALYST_KEYS = ("news", "fundamentals", "strategy")
TITLES = {"news": "News & Sentiment", "fundamentals": "Fundamentals", "strategy": "Strategy Fit"}
KINDS = {"news": ["news"], "fundamentals": ["fundamental", "price"], "strategy": ["fundamental", "price", "news"]}
FOCUS = {
    "news": "Identify the 3-6 most important recent developments, what they mean for the business, and how "
            "sentiment is trending. Ignore items that are not really about this company.",
    "fundamentals": "Assess financial health, growth, profitability and valuation from the reported figures and "
                    "price data. Say plainly which figures are missing.",
    "strategy": "Check the stock against EVERY strategy rule listed. For each rule return result pass, fail or "
                "unknown (unknown when the evidence needed is missing) with the evidence IDs used. Then summarize "
                "the overall fit in the summary.",
}
SYSTEM = """You are the {title} analyst on an investment research team writing for an individual investor.
Today is {as_of}. You know nothing that happened after {as_of}; do not use outside knowledge.
Use ONLY the evidence provided. Every claim must cite at least one evidence ID exactly as shown in square
brackets (without the brackets), e.g. "news:3" or "fund:revenue". Never invent numbers.
If the evidence is too thin to judge, set insufficient_data to true and explain in the summary.
signal: -2 strongly negative, -1 negative, 0 neutral or mixed, 1 positive, 2 strongly positive for shareholders."""


@dataclass
class AnalystContext:
    ticker: str
    company: str
    as_of: str
    evidence: EvidenceStore
    sentiment_note: str
    strategy: dict


def _user_prompt(key: str, ctx: AnalystContext) -> str:
    parts = [f"Company: {ctx.company} ({ctx.ticker}). As-of date: {ctx.as_of}.", f"Task: {FOCUS[key]}"]
    if key in ("news", "strategy"):
        parts.append(f"News sentiment (scored by our model): {ctx.sentiment_note}")
    if key == "strategy":
        rules = "\n".join(f"- {r}" for r in ctx.strategy["rules"])
        parts.append(f"Strategy: {ctx.strategy['name']} — {ctx.strategy['description']}\nRules:\n{rules}")
    max_chars = 300 if key == "strategy" else 800
    parts.append("Evidence:\n" + ctx.evidence.render(kinds=KINDS[key], max_chars=max_chars))
    return "\n\n".join(parts)


def run_analyst(llm: LLM, key: str, ctx: AnalystContext, *, model: str, trace: Trace) -> AnalystReport:
    report = llm.structured(
        step=f"analyst:{key}", model=model, system=SYSTEM.format(title=TITLES[key], as_of=ctx.as_of),
        user=_user_prompt(key, ctx), schema=AnalystReport, trace=trace,
    )
    for claim in report.claims:
        claim.evidence_ids = [i for i in claim.evidence_ids if ctx.evidence.has(i)]
    for rule in report.rules:
        rule.evidence_ids = [i for i in rule.evidence_ids if ctx.evidence.has(i)]
    if key != "strategy":
        report.rules = []
    return report
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `uv run pytest tests/test_gather.py tests/test_analysts.py -q`
Expected: `6 passed`

- [ ] **Step 7: Commit**

```bash
git add backend/app/agents/gather.py backend/app/strategies.py backend/app/agents/analysts.py backend/tests/test_gather.py backend/tests/test_analysts.py
git commit -m "feat: gather step, strategy presets and specialist analysts"
```

---

### Task 9: Lead agent with budgeted follow-up tools

**Files:**
- Create: `backend/app/agents/lead.py`
- Test: `backend/tests/test_lead.py`

**Interfaces:**
- Consumes: `ToolSpec`, `LLM.agent_loop`, `edgar.get_filing_text/get_fundamentals`, `news.get_news`, `format_fundamentals`, `TITLES`, `Memo`.
- Produces (`app.agents.lead`): `LeadContext(ticker, company, as_of, strategy: dict, evidence: EvidenceStore, reports: dict[str, AnalystReport], filings: dict[str, str], gaps: list[str])`; `build_tools(ctx) -> list[ToolSpec]` with tools `read_filing{filing_id, section?}`, `search_news{days}`, `peer_fundamentals{peer_ticker}`, each adding new citable evidence (`<filing_id>:text`, `news:<n>`, `peer:<TICKER>`); `run_lead(llm, ctx, *, model, trace, max_tool_calls, on_tool_call=None) -> Memo` (drops non-existent evidence IDs; caps confidence at 0.5 when `ctx.gaps` is non-empty or any report has `insufficient_data`).

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_lead.py`:

```python
from fake_sources import AS_OF, install
from fakes import FakeLLM, default_responders

from app.agents.gather import gather
from app.agents.lead import LeadContext, build_tools, run_lead
from app.agents.schemas import AnalystReport, Claim
from app.evidence import EvidenceStore
from app.llm import Trace
from app.strategies import get_strategy


def _ctx(monkeypatch, gaps=None, insufficient=False):
    install(monkeypatch)
    ev = EvidenceStore()
    g = gather("TEST", AS_OF, ev)
    reports = {k: AnalystReport(summary=f"{k} summary", claims=[Claim(text="x", evidence_ids=["price:summary"])],
                                signal=1, insufficient_data=insufficient)
               for k in ("news", "fundamentals", "strategy")}
    return LeadContext(ticker="TEST", company="Test Corp", as_of=AS_OF, strategy=get_strategy("value"),
                       evidence=ev, reports=reports, filings=g.filings, gaps=gaps if gaps is not None else g.gaps)


def test_tools_add_citable_evidence(monkeypatch):
    ctx = _ctx(monkeypatch)
    tools = {t.name: t for t in build_tools(ctx)}
    out = tools["read_filing"].fn({"filing_id": "filing:8-K-2026-05-20", "section": "Risk Factors"})
    assert out.startswith("[filing:8-K-2026-05-20:text]") and "supply chain" in out
    assert ctx.evidence.get("filing:8-K-2026-05-20:text").kind == "filing"
    assert "Unknown filing_id" in tools["read_filing"].fn({"filing_id": "filing:nope"})
    assert "[peer:PEER]" in tools["peer_fundamentals"].fn({"peer_ticker": "peer"})
    assert "No additional news" in tools["search_news"].fn({"days": 90})  # fake returns same items


def test_run_lead_executes_script_and_cleans_memo(monkeypatch):
    ctx = _ctx(monkeypatch)
    llm = FakeLLM(default_responders(), tool_script=[("read_filing", {"filing_id": "filing:8-K-2026-05-20"})])
    seen = []
    memo = run_lead(llm, ctx, model="strong", trace=Trace(), max_tool_calls=3,
                    on_tool_call=lambda n, a: seen.append(n))
    assert seen == ["read_filing"] and memo.confidence == 0.8
    user = llm.calls[0]["user"]
    assert "News & Sentiment analyst" in user and "filing:8-K-2026-05-20" in user and "P/E ratio below 20" in user
    assert set(llm.calls[0]["tools"]) == {"read_filing", "search_news", "peer_fundamentals"}


def test_confidence_capped_when_data_missing(monkeypatch):
    memo = run_lead(FakeLLM(default_responders()), _ctx(monkeypatch, gaps=["news (no articles)"]),
                    model="strong", trace=Trace(), max_tool_calls=3)
    assert memo.confidence == 0.5
    memo = run_lead(FakeLLM(default_responders()), _ctx(monkeypatch, gaps=[], insufficient=True),
                    model="strong", trace=Trace(), max_tool_calls=3)
    assert memo.confidence == 0.5
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_lead.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.agents.lead'`

- [ ] **Step 3: Implement `backend/app/agents/lead.py`**

```python
from dataclasses import dataclass
from typing import Callable

from ..data import edgar, news
from ..evidence import Evidence, EvidenceStore
from ..llm import LLM, ToolSpec, Trace
from .analysts import TITLES
from .gather import format_fundamentals
from .schemas import AnalystReport, Memo

SYSTEM = """You are the lead analyst on an investment research team. You write a research memo for an individual
investor who follows the {strategy} strategy. Today is {as_of}; ignore anything you may know after this date.

First decide whether anything the analysts reported needs checking. You may call up to {budget} research tools
(e.g. read the 8-K behind a news item, widen the news window, compare a peer's fundamentals). Then call submit_memo.

Memo rules:
- stance is whether the stock fits the {strategy} strategy right now: Bullish, Neutral or Bearish.
- confidence (0-1) reflects how strong the evidence is and how much the analysts agree.
- claims: 6-12 statements covering every factual statement in thesis, bull_case and bear_case. Each cites evidence
  IDs exactly as shown. Never cite an ID that does not appear in the evidence or tool results.
- This is research, not personalized financial advice: never tell the reader to buy or sell."""


@dataclass
class LeadContext:
    ticker: str
    company: str
    as_of: str
    strategy: dict
    evidence: EvidenceStore
    reports: dict[str, AnalystReport]
    filings: dict[str, str]
    gaps: list[str]


def build_tools(ctx: LeadContext) -> list[ToolSpec]:
    def read_filing(args: dict) -> str:
        fid = args.get("filing_id", "")
        url = ctx.filings.get(fid)
        if url is None:
            return f"Unknown filing_id '{fid}'. Available: {', '.join(ctx.filings) or 'none'}"
        text = edgar.get_filing_text(url, args.get("section"))[:6000]
        eid = ctx.evidence.add(Evidence(id=f"{fid}:text", kind="filing", title=f"Text of {fid}", content=text,
                                        date=ctx.evidence.get(fid).date if ctx.evidence.has(fid) else None, url=url))
        return f"[{eid}]\n{text}"

    def search_news(args: dict) -> str:
        days = max(7, min(180, int(args.get("days", 90))))
        known = {e.title.lower() for e in ctx.evidence.by_kind("news")}
        start = len(ctx.evidence.by_kind("news"))
        added = []
        for item in news.get_news(ctx.ticker, ctx.as_of, days=days, limit=60):
            if item["headline"].lower() in known:
                continue
            known.add(item["headline"].lower())
            added.append(ctx.evidence.add(Evidence(
                id=f"news:{start + len(added)}", kind="news", title=item["headline"],
                content=item["summary"] or item["headline"], date=item["date"], url=item["url"])))
        return ctx.evidence.render(ids=added, max_chars=400) if added else "No additional news in that window."

    def peer_fundamentals(args: dict) -> str:
        f = edgar.get_fundamentals(args["peer_ticker"], ctx.as_of)
        lines = [line for _, line in format_fundamentals(f)] if f.get("fiscal_year_end") else []
        content = f"{f['company']} ({f['ticker']}):\n" + ("\n".join(lines) or "No annual data filed before as-of date.")
        eid = ctx.evidence.add(Evidence(id=f"peer:{f['ticker']}", kind="fundamental",
                                        title=f"Peer fundamentals: {f['ticker']}", content=content, date=f.get("filed")))
        return f"[{eid}]\n{content}"

    return [
        ToolSpec("read_filing", "Read the text of one SEC filing listed in the evidence (optionally jump to a section).",
                 {"type": "object", "properties": {
                     "filing_id": {"type": "string", "description": "e.g. filing:8-K-2026-05-20"},
                     "section": {"type": "string", "description": "Optional phrase to jump to, e.g. 'Risk Factors'"}},
                  "required": ["filing_id"]}, read_filing),
        ToolSpec("search_news", "Fetch company news over a longer window (7-180 days before the as-of date).",
                 {"type": "object", "properties": {"days": {"type": "integer", "minimum": 7, "maximum": 180}},
                  "required": ["days"]}, search_news),
        ToolSpec("peer_fundamentals", "Get annual fundamentals for a peer company, as of the same date.",
                 {"type": "object", "properties": {"peer_ticker": {"type": "string"}},
                  "required": ["peer_ticker"]}, peer_fundamentals),
    ]


def _render_reports(reports: dict[str, AnalystReport]) -> str:
    parts = []
    for key, r in reports.items():
        flag = ", INSUFFICIENT DATA" if r.insufficient_data else ""
        lines = [f"## {TITLES[key]} analyst (signal {r.signal:+d}{flag})", r.summary]
        lines += [f"- {c.text} [{', '.join(c.evidence_ids)}]" for c in r.claims]
        lines += [f"- Rule: {x.rule} -> {x.result} [{', '.join(x.evidence_ids)}]" for x in r.rules]
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def run_lead(llm: LLM, ctx: LeadContext, *, model: str, trace: Trace, max_tool_calls: int,
             on_tool_call: Callable[[str, dict], None] | None = None) -> Memo:
    rules = "\n".join(f"- {r}" for r in ctx.strategy["rules"])
    user = "\n\n".join([
        f"Company: {ctx.company} ({ctx.ticker}). As-of date: {ctx.as_of}.",
        f"Strategy: {ctx.strategy['name']} — {ctx.strategy['description']}\nRules:\n{rules}",
        f"Data gaps: {'; '.join(ctx.gaps) or 'none'}",
        "Analyst reports:\n" + _render_reports(ctx.reports),
        "Evidence you may cite:\n" + ctx.evidence.render(max_chars=400),
        f"Filings you can open with read_filing: {', '.join(ctx.filings) or 'none'}",
    ])
    memo = llm.agent_loop(
        step="lead", model=model,
        system=SYSTEM.format(strategy=ctx.strategy["name"], as_of=ctx.as_of, budget=max_tool_calls),
        user=user, tools=build_tools(ctx), final_schema=Memo, max_tool_calls=max_tool_calls,
        trace=trace, on_tool_call=on_tool_call,
    )
    for claim in memo.claims:
        claim.evidence_ids = [i for i in claim.evidence_ids if ctx.evidence.has(i)]
    if ctx.gaps or any(r.insufficient_data for r in ctx.reports.values()):
        memo.confidence = min(memo.confidence, 0.5)
    return memo
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_lead.py -q`
Expected: `3 passed`

- [ ] **Step 5: Commit**

```bash
git add backend/app/agents/lead.py backend/tests/test_lead.py
git commit -m "feat: lead agent with budgeted follow-up research tools"
```

---

### Task 10: Verifier

**Files:**
- Create: `backend/app/agents/verifier.py`
- Test: `backend/tests/test_verifier.py`

**Interfaces:**
- Consumes: `Memo`, `Verification`, `EvidenceStore`.
- Produces (`app.agents.verifier`): `verify(llm, memo: Memo, evidence: EvidenceStore, *, model: str, trace: Trace, threshold: float) -> dict` returning `{verdicts: [{index, text, evidence_ids, verdict, reason}], faithfulness: float, unsupported_rate: float, low_reliability: bool}`. `faithfulness = supported / total`; claims with no evidence are always `unsupported`; missing verdicts default to `unsupported`; zero claims → faithfulness 0 and low reliability.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_verifier.py`:

```python
from fakes import FakeLLM

from app.agents.schemas import Claim, ClaimVerdict, Memo, Verification
from app.agents.verifier import verify
from app.evidence import Evidence, EvidenceStore
from app.llm import Trace


def _memo(claims):
    return Memo(stance="Neutral", confidence=0.5, thesis="t", bull_case="b", bear_case="r", risks=[],
                strategy_fit_summary="s", claims=claims)


def _evidence():
    ev = EvidenceStore()
    ev.add(Evidence(id="fund:revenue", kind="fundamental", title="Revenue", content="Revenue: $120.00"))
    return ev


def test_verify_scores_and_flags():
    claims = [Claim(text="Revenue was $120.", evidence_ids=["fund:revenue"]),
              Claim(text="Revenue was $500.", evidence_ids=["fund:revenue"]),
              Claim(text="No source.", evidence_ids=[])]
    llm = FakeLLM({"Verification": lambda u: Verification(verdicts=[
        ClaimVerdict(index=0, verdict="supported", reason="matches"),
        ClaimVerdict(index=1, verdict="unsupported", reason="wrong number"),
        ClaimVerdict(index=2, verdict="supported", reason="model was lenient")])})
    out = verify(llm, _memo(claims), _evidence(), model="strong", trace=Trace(), threshold=0.30)
    assert [v["verdict"] for v in out["verdicts"]] == ["supported", "unsupported", "unsupported"]
    assert out["faithfulness"] == round(1 / 3, 3) and out["unsupported_rate"] == round(2 / 3, 3)
    assert out["low_reliability"] is True
    prompt = llm.calls[0]["user"]
    assert "Claim 0: Revenue was $120." in prompt and "[fund:revenue] Revenue: $120.00" in prompt
    assert "(no evidence cited)" in prompt


def test_missing_verdict_defaults_to_unsupported():
    llm = FakeLLM({"Verification": lambda u: Verification(verdicts=[])})
    out = verify(llm, _memo([Claim(text="x", evidence_ids=["fund:revenue"])]), _evidence(),
                 model="strong", trace=Trace(), threshold=0.30)
    assert out["verdicts"][0]["verdict"] == "unsupported" and "No verdict" in out["verdicts"][0]["reason"]


def test_all_supported_is_reliable():
    llm = FakeLLM({"Verification": lambda u: Verification(verdicts=[ClaimVerdict(index=0, verdict="supported", reason="")])})
    out = verify(llm, _memo([Claim(text="x", evidence_ids=["fund:revenue"])]), _evidence(),
                 model="strong", trace=Trace(), threshold=0.30)
    assert out["faithfulness"] == 1.0 and out["low_reliability"] is False


def test_no_claims_is_low_reliability():
    out = verify(FakeLLM({}), _memo([]), _evidence(), model="strong", trace=Trace(), threshold=0.30)
    assert out == {"verdicts": [], "faithfulness": 0.0, "unsupported_rate": 1.0, "low_reliability": True}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_verifier.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.agents.verifier'`

- [ ] **Step 3: Implement `backend/app/agents/verifier.py`**

```python
from ..evidence import EvidenceStore
from ..llm import LLM, Trace
from .schemas import Memo, Verification

SYSTEM = """You are a strict fact-checker. For each numbered claim, decide whether the evidence shown with it
supports the claim.
- supported: the evidence states or directly implies the claim (numbers must match after rounding).
- partially: part of the claim is supported but part is missing, overstated, or not in the evidence.
- unsupported: the evidence does not support the claim, contradicts it, or no evidence is cited.
Judge ONLY against the evidence shown, never your own knowledge. Return one verdict per claim index."""


def verify(llm: LLM, memo: Memo, evidence: EvidenceStore, *, model: str, trace: Trace, threshold: float) -> dict:
    if not memo.claims:
        return {"verdicts": [], "faithfulness": 0.0, "unsupported_rate": 1.0, "low_reliability": True}

    blocks = []
    for i, claim in enumerate(memo.claims):
        cited = [evidence.get(eid) for eid in claim.evidence_ids if evidence.has(eid)]
        ev_text = "\n".join(f"  [{e.id}] {e.content[:1500]}" for e in cited) or "  (no evidence cited)"
        blocks.append(f"Claim {i}: {claim.text}\nEvidence:\n{ev_text}")

    result = llm.structured(step="verifier", model=model, system=SYSTEM, user="\n\n".join(blocks),
                            schema=Verification, trace=trace)
    by_index = {v.index: v for v in result.verdicts}

    verdicts = []
    for i, claim in enumerate(memo.claims):
        v = by_index.get(i)
        if not claim.evidence_ids:
            verdict, reason = "unsupported", "No evidence cited."
        elif v is None:
            verdict, reason = "unsupported", "No verdict returned by verifier."
        else:
            verdict, reason = v.verdict, v.reason
        verdicts.append({"index": i, "text": claim.text, "evidence_ids": claim.evidence_ids,
                         "verdict": verdict, "reason": reason})

    n = len(verdicts)
    supported = sum(v["verdict"] == "supported" for v in verdicts)
    unsupported = sum(v["verdict"] == "unsupported" for v in verdicts)
    return {"verdicts": verdicts, "faithfulness": round(supported / n, 3),
            "unsupported_rate": round(unsupported / n, 3), "low_reliability": unsupported / n > threshold}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_verifier.py -q`
Expected: `4 passed`

- [ ] **Step 5: Commit**

```bash
git add backend/app/agents/verifier.py backend/tests/test_verifier.py
git commit -m "feat: claim-level verifier with faithfulness score"
```

---

### Task 11: Research pipeline, portfolio runner and CLI

**Files:**
- Create: `backend/app/pipeline.py`, `backend/app/portfolio.py`, `backend/app/cli.py`
- Test: `backend/tests/test_pipeline.py`

**Interfaces:**
- Consumes: everything from Tasks 2–10.
- Produces (`app.pipeline`): `DISCLAIMER: str`; `RunTimeout(RuntimeError)`; `run_research(ticker: str, strategy_id: str, as_of: str | None = None, *, llm: LLM, save: bool = True) -> Iterator[dict]`. Events:
  - `{"type": "step", "step": str, "status": "running" | "done", "detail": str}`. Step names: `gather`, `sentiment`, `analysts`, `analyst:news|fundamentals|strategy`, `lead`, `lead:tool`, `verifier`.
  - Exactly one terminal event: `{"type": "memo", "memo_id": str, "record": dict}` or `{"type": "error", "message": str}`.
- The memo **record** (stored and sent to the UI) has keys: `id, ticker, company, strategy_id, strategy_name, as_of, created_at, stance, confidence, faithfulness, low_reliability, memo, analysts, verification, sentiment{mean, n, trend, items}, price_series[{date, close}], evidence, trace{calls, tool_calls, totals}, gaps, disclaimer, duration_s`.
- Produces (`app.portfolio`): `run_portfolio(tickers: list[str], strategy_id: str, as_of: str | None = None, *, llm: LLM) -> Iterator[dict]`. It yields step events tagged with `ticker`, plus `{"type": "portfolio_row", ticker, memo_id?, stance?, confidence?, faithfulness?, low_reliability?, thesis?, error?}`, then a final `{"type": "portfolio_summary", summary, flagged: [{ticker, reason}]}`, or `{"type": "error", "message"}` when there are no tickers.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_pipeline.py`:

```python
from fake_sources import AS_OF, install
from fakes import FakeLLM, default_responders

from app import store
from app.pipeline import DISCLAIMER, run_research
from app.portfolio import run_portfolio


def test_research_end_to_end(monkeypatch):
    install(monkeypatch)
    llm = FakeLLM(default_responders(), tool_script=[("read_filing", {"filing_id": "filing:8-K-2026-05-20"})])
    events = list(run_research("test", "value", AS_OF, llm=llm))

    steps = [e["step"] for e in events if e["type"] == "step" and e["status"] == "done"]
    assert steps[:2] == ["gather", "sentiment"]
    assert {"analyst:news", "analyst:fundamentals", "analyst:strategy", "lead:tool", "lead", "verifier"} <= set(steps)

    final = events[-1]
    assert final["type"] == "memo"
    rec = final["record"]
    assert rec["ticker"] == "TEST" and rec["stance"] == "Bullish" and rec["confidence"] == 0.8
    assert rec["faithfulness"] == 0.5 and rec["low_reliability"] is True   # one claim has no evidence
    assert rec["disclaimer"] == DISCLAIMER and rec["sentiment"]["mean"] == 0.5
    assert any(e["id"] == "filing:8-K-2026-05-20:text" for e in rec["evidence"])
    assert rec["trace"]["totals"]["tool_calls"] == 1 and rec["price_series"][-1]["date"] <= AS_OF
    assert store.get_memo(final["memo_id"])["id"] == final["memo_id"]

    models = {c["step"]: c["model"] for c in llm.calls}
    assert models["sentiment"] == "claude-haiku-4-5" and models["lead"] == "claude-sonnet-4-5"


def test_research_unknown_ticker_and_strategy(monkeypatch):
    install(monkeypatch)
    llm = FakeLLM(default_responders())
    assert list(run_research("NOPE", "value", AS_OF, llm=llm))[-1]["type"] == "error"
    events = list(run_research("TEST", "nope", AS_OF, llm=llm))
    assert events == [{"type": "error", "message": "Unknown strategy 'nope'"}]


def test_research_llm_failure_becomes_error_event(monkeypatch):
    install(monkeypatch)
    responders = default_responders()
    responders["Memo"] = lambda u: (_ for _ in ()).throw(RuntimeError("model down"))
    events = list(run_research("TEST", "value", AS_OF, llm=FakeLLM(responders)))
    assert events[-1] == {"type": "error", "message": "RuntimeError: model down"}


def test_portfolio_runs_each_ticker_and_summarizes(monkeypatch):
    install(monkeypatch)
    events = list(run_portfolio(["TEST", "PEER", "NOPE"], "value", AS_OF, llm=FakeLLM(default_responders())))
    rows = {e["ticker"]: e for e in events if e["type"] == "portfolio_row"}
    assert rows["TEST"]["stance"] == "Bullish" and rows["PEER"]["memo_id"]
    assert "Unknown ticker" in rows["NOPE"]["error"]
    assert events[-1]["type"] == "portfolio_summary" and events[-1]["flagged"][0]["ticker"] == "TEST"
    assert any(e["type"] == "step" and e.get("ticker") == "PEER" for e in events)
    assert list(run_portfolio([], "value", llm=FakeLLM({})))[0]["type"] == "error"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_pipeline.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.pipeline'`

- [ ] **Step 3: Implement `backend/app/pipeline.py`**

```python
import json
import queue
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from typing import Iterator

from . import store, strategies
from .agents.analysts import ANALYST_KEYS, AnalystContext, run_analyst
from .agents.gather import gather
from .agents.lead import LeadContext, run_lead
from .agents.sentiment import score_texts, sentiment_trend, weighted_mean
from .agents.verifier import verify
from .config import get_settings
from .data.edgar import UnknownTicker
from .evidence import EvidenceStore
from .llm import LLM, Trace

DISCLAIMER = ("This is AI-generated research for educational purposes, not personalized financial advice. "
              "It can be wrong; verify before making investment decisions.")


class RunTimeout(RuntimeError):
    pass


def _step(name: str, status: str, detail: str = "") -> dict:
    return {"type": "step", "step": name, "status": status, "detail": detail}


def run_research(ticker: str, strategy_id: str, as_of: str | None = None, *, llm: LLM,
                 save: bool = True) -> Iterator[dict]:
    s = get_settings()
    t0 = time.monotonic()
    as_of = as_of or date.today().isoformat()
    trace, evidence = Trace(), EvidenceStore()

    def check_time() -> None:
        if time.monotonic() - t0 > s.run_timeout_s:
            raise RunTimeout(f"run exceeded {s.run_timeout_s}s")

    strategy = strategies.get_strategy(strategy_id)
    if strategy is None:
        yield {"type": "error", "message": f"Unknown strategy '{strategy_id}'"}
        return

    try:
        yield _step("gather", "running", "Fetching prices, fundamentals, news and filings")
        g = gather(ticker, as_of, evidence)
        missing = f"; missing: {', '.join(g.gaps)}" if g.gaps else ""
        yield _step("gather", "done", f"{len(evidence.all())} evidence items{missing}")
        check_time()

        news_ev = evidence.by_kind("news")
        yield _step("sentiment", "running", f"Scoring {len(news_ev)} news items")
        scores = score_texts(llm, [(e.id, f"{e.title}. {e.content}") for e in news_ev], model=s.fast_model,
                             trace=trace, subject=f"{g.company} ({g.ticker})") if news_ev else {}
        s_mean, trend = weighted_mean(scores), sentiment_trend(news_ev, scores)
        yield _step("sentiment", "done", f"Relevance-weighted mean {s_mean:+.2f}" if s_mean is not None
                    else "No news to score")
        check_time()

        note = (f"relevance-weighted mean {s_mean:+.2f} on a -1..+1 scale over {len(scores)} items; daily trend: "
                + ", ".join(f"{p['date']} {p['score']:+.2f}" for p in trend[-10:])) if s_mean is not None \
            else "no scored news"
        ctx = AnalystContext(ticker=g.ticker, company=g.company, as_of=as_of, evidence=evidence,
                             sentiment_note=note, strategy=strategy)
        yield _step("analysts", "running", "News, fundamentals and strategy-fit analysts working in parallel")
        reports = {}
        with ThreadPoolExecutor(max_workers=len(ANALYST_KEYS)) as pool:
            futures = {pool.submit(run_analyst, llm, k, ctx, model=s.fast_model, trace=trace): k for k in ANALYST_KEYS}
            for fut in as_completed(futures):
                key = futures[fut]
                reports[key] = fut.result()
                flag = " (insufficient data)" if reports[key].insufficient_data else ""
                yield _step(f"analyst:{key}", "done", f"signal {reports[key].signal:+d}{flag}")
        reports = {k: reports[k] for k in ANALYST_KEYS}
        yield _step("analysts", "done")
        check_time()

        yield _step("lead", "running", "Lead analyst reviewing reports and following up")
        lctx = LeadContext(ticker=g.ticker, company=g.company, as_of=as_of, strategy=strategy, evidence=evidence,
                           reports=reports, filings=g.filings, gaps=g.gaps)
        tool_events: queue.Queue = queue.Queue()
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(run_lead, llm, lctx, model=s.strong_model, trace=trace,
                              max_tool_calls=s.max_followup_calls,
                              on_tool_call=lambda name, args: tool_events.put((name, args)))
            while not (fut.done() and tool_events.empty()):
                try:
                    name, args = tool_events.get(timeout=0.25)
                    yield _step("lead:tool", "done", f"{name} {json.dumps(args)}")
                except queue.Empty:
                    pass
            memo = fut.result()
        yield _step("lead", "done", f"{memo.stance}, {memo.confidence:.0%} confidence")
        check_time()

        yield _step("verifier", "running", f"Checking {len(memo.claims)} claims against their sources")
        ver = verify(llm, memo, evidence, model=s.strong_model, trace=trace, threshold=s.low_reliability_threshold)
        warn = " — LOW RELIABILITY" if ver["low_reliability"] else ""
        yield _step("verifier", "done", f"{ver['faithfulness']:.0%} of claims supported{warn}")

        record = {
            "id": uuid.uuid4().hex[:12],
            "ticker": g.ticker, "company": g.company, "strategy_id": strategy["id"], "strategy_name": strategy["name"],
            "as_of": as_of, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "stance": memo.stance, "confidence": memo.confidence,
            "faithfulness": ver["faithfulness"], "low_reliability": ver["low_reliability"],
            "memo": memo.model_dump(), "analysts": {k: r.model_dump() for k, r in reports.items()},
            "verification": ver,
            "sentiment": {"mean": s_mean, "n": len(scores), "trend": trend,
                          "items": [v.model_dump() for v in scores.values()]},
            "price_series": [{"date": r["date"], "close": r["close"]} for r in g.prices[-260:]],
            "evidence": evidence.to_list(), "trace": trace.to_dict(), "gaps": g.gaps,
            "disclaimer": DISCLAIMER, "duration_s": round(time.monotonic() - t0, 1),
        }
        if save:
            store.save_memo(record)
        yield {"type": "memo", "memo_id": record["id"], "record": record}
    except UnknownTicker as exc:
        yield {"type": "error", "message": str(exc)}
    except Exception as exc:
        yield {"type": "error", "message": f"{type(exc).__name__}: {exc}"}
```

- [ ] **Step 4: Implement `backend/app/portfolio.py`**

```python
import queue
from concurrent.futures import ThreadPoolExecutor
from typing import Iterator

from .agents.schemas import PortfolioSummary
from .config import get_settings
from .llm import LLM, Trace
from .pipeline import run_research

_DONE = object()


def run_portfolio(tickers: list[str], strategy_id: str, as_of: str | None = None, *, llm: LLM) -> Iterator[dict]:
    if not tickers:
        yield {"type": "error", "message": "Portfolio is empty. Add holdings first."}
        return

    events: queue.Queue = queue.Queue()

    def worker(ticker: str) -> None:
        try:
            for ev in run_research(ticker, strategy_id, as_of, llm=llm):
                events.put({**ev, "ticker": ticker})
        finally:
            events.put(_DONE)

    rows = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for t in tickers:
            pool.submit(worker, t)
        remaining = len(tickers)
        while remaining:
            ev = events.get()
            if ev is _DONE:
                remaining -= 1
                continue
            if ev["type"] == "memo":
                r = ev["record"]
                row = {"type": "portfolio_row", "ticker": ev["ticker"], "memo_id": ev["memo_id"],
                       "stance": r["stance"], "confidence": r["confidence"], "faithfulness": r["faithfulness"],
                       "low_reliability": r["low_reliability"], "thesis": r["memo"]["thesis"]}
            elif ev["type"] == "error":
                row = {"type": "portfolio_row", "ticker": ev["ticker"], "error": ev["message"]}
            else:
                yield ev
                continue
            rows.append(row)
            yield row

    ok = [r for r in rows if "error" not in r]
    if not ok:
        yield {"type": "portfolio_summary", "summary": "No holdings could be researched.", "flagged": []}
        return
    listing = "\n".join(
        f"- {r['ticker']}: {r['stance']} ({r['confidence']:.0%} confidence, {r['faithfulness']:.0%} of claims "
        f"verified{', LOW RELIABILITY' if r['low_reliability'] else ''}). {r['thesis']}" for r in ok)
    s = get_settings()
    summary = llm.structured(
        step="portfolio_summary", model=s.fast_model,
        system="Summarize research results for an individual investor's portfolio in 3-5 sentences. Flag holdings "
               "that are Bearish, low-confidence or low-reliability, with a one-line reason each. Research only, "
               "never advice to buy or sell.",
        user=f"Strategy: {strategy_id}\nHoldings:\n{listing}", schema=PortfolioSummary, trace=Trace())
    yield {"type": "portfolio_summary", **summary.model_dump()}
```

- [ ] **Step 5: Implement `backend/app/cli.py`**

```python
"""Run one research memo from the terminal.

Usage (from backend/): uv run python -m app.cli AAPL --strategy value [--as-of 2026-06-15]
"""
import argparse
import sys

from .llm import ParleyLLM
from .pipeline import run_research


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("ticker")
    p.add_argument("--strategy", default="value")
    p.add_argument("--as-of", default=None)
    a = p.parse_args()
    for ev in run_research(a.ticker, a.strategy, a.as_of, llm=ParleyLLM()):
        if ev["type"] == "step":
            print(f"[{ev['status']:>7}] {ev['step']}: {ev['detail']}")
        elif ev["type"] == "error":
            print("ERROR:", ev["message"])
            sys.exit(1)
        else:
            r, m = ev["record"], ev["record"]["memo"]
            print(f"\n{r['ticker']} ({r['strategy_name']}) — {m['stance']}, {m['confidence']:.0%} confidence, "
                  f"{r['faithfulness']:.0%} of claims verified\n\n{m['thesis']}\n")
            t = r["trace"]["totals"]
            print(f"Saved memo {ev['memo_id']} · {r['duration_s']}s · {t['llm_calls']} LLM calls · "
                  f"~${t['cost_usd']:.3f} at list price")


if __name__ == "__main__":
    main()
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `uv run pytest -q`
Expected: all tests pass.

- [ ] **Step 7: Live end-to-end run (network + Parley)**

Run: `uv run python -m app.cli AAPL --strategy value --as-of 2026-06-15`
Expected: step lines for gather → sentiment → three analysts → lead (maybe `lead:tool` lines) → verifier, then a memo summary and `Saved memo …`. Check: it finishes in under 120 s, faithfulness is above 50%, and the cost is a few cents. If faithfulness is low, look at `verification.verdicts` in the saved record and tighten the lead or analyst prompts. Write down what you changed; it's material for the "failure modes" slide.

- [ ] **Step 8: Commit**

```bash
git add backend/app/pipeline.py backend/app/portfolio.py backend/app/cli.py backend/tests/test_pipeline.py
git commit -m "feat: research pipeline, portfolio runner and CLI"
```

---

### Task 12: FastAPI app with SSE streaming

**Files:**
- Create: `backend/app/api.py`
- Test: `backend/tests/test_api.py`

**Interfaces:**
- Consumes: `run_research`, `run_portfolio`, `strategies`, `store`, `edgar.resolve_ticker`, `prices.get_price_history`, `ParleyLLM`.
- Produces: HTTP API (the frontend contract):
  - `GET /api/health` → `{"ok": true}`
  - `GET /api/strategies` → `Strategy[]`; `PUT /api/strategies/{id}` body `{rules: string[], description?: string}` → `Strategy` (404 if unknown)
  - `POST /api/research` body `{ticker, strategy_id, as_of?: "YYYY-MM-DD"}` → `text/event-stream`. Each message is `data: <json event>\n\n` using the event shapes from Task 11. Returns 400 for an unknown ticker or strategy or a future `as_of`, and 502 if SEC is unreachable.
  - `GET /api/memos` → `MemoSummary[]`; `GET /api/memos/{id}` → record (404); `GET /api/sentiment/{id}` → `record.sentiment` (404)
  - `GET /api/prices/{ticker}?as_of=` → `[{date, close, volume}]`
  - `GET /api/portfolio` → `{holdings: Holding[]}`; `PUT /api/portfolio` body `{holdings: [{ticker, shares?}]}` → same (400 listing unknown tickers)
  - `POST /api/portfolio/run` body `{strategy_id, as_of?}` → SSE stream of portfolio events (400 if no holdings)
- Produces: `get_llm()` FastAPI dependency (tests override it).

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_api.py`:

```python
import json

import pytest
from fake_sources import AS_OF, install
from fakes import FakeLLM, default_responders
from fastapi.testclient import TestClient

from app.api import app, get_llm


@pytest.fixture
def client(monkeypatch):
    install(monkeypatch)
    app.dependency_overrides[get_llm] = lambda: FakeLLM(default_responders())
    yield TestClient(app)
    app.dependency_overrides.clear()


def sse_events(text):
    return [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]


def test_health_and_strategies(client):
    assert client.get("/api/health").json() == {"ok": True}
    assert len(client.get("/api/strategies").json()) == 4
    r = client.put("/api/strategies/growth", json={"rules": ["Revenue growth above 25%"]})
    assert r.status_code == 200 and r.json()["rules"] == ["Revenue growth above 25%"]
    assert client.put("/api/strategies/nope", json={"rules": []}).status_code == 404


def test_research_stream_and_memo_endpoints(client):
    r = client.post("/api/research", json={"ticker": "test", "strategy_id": "value", "as_of": AS_OF})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = sse_events(r.text)
    assert events[0]["type"] == "step" and events[-1]["type"] == "memo"
    memo_id = events[-1]["memo_id"]
    assert client.get("/api/memos").json()[0]["id"] == memo_id
    assert client.get(f"/api/memos/{memo_id}").json()["ticker"] == "TEST"
    assert client.get(f"/api/sentiment/{memo_id}").json()["mean"] == 0.5
    assert client.get("/api/memos/missing").status_code == 404


def test_research_validation(client):
    assert client.post("/api/research", json={"ticker": "NOPE", "strategy_id": "value"}).status_code == 400
    assert client.post("/api/research", json={"ticker": "TEST", "strategy_id": "nope"}).status_code == 400
    assert client.post("/api/research", json={"ticker": "TEST", "strategy_id": "value",
                                              "as_of": "2999-01-01"}).status_code == 400


def test_prices(client):
    rows = client.get("/api/prices/TEST", params={"as_of": AS_OF}).json()
    assert rows[-1]["date"] <= AS_OF


def test_portfolio_crud_and_run(client):
    assert client.post("/api/portfolio/run", json={"strategy_id": "value"}).status_code == 400
    assert client.put("/api/portfolio", json={"holdings": [{"ticker": "NOPE"}]}).status_code == 400
    r = client.put("/api/portfolio", json={"holdings": [{"ticker": "test", "shares": 5}, {"ticker": "PEER"}]})
    assert r.json() == {"holdings": [{"ticker": "PEER", "shares": None}, {"ticker": "TEST", "shares": 5.0}]}
    events = sse_events(client.post("/api/portfolio/run", json={"strategy_id": "value", "as_of": AS_OF}).text)
    assert {e["ticker"] for e in events if e["type"] == "portfolio_row"} == {"TEST", "PEER"}
    assert events[-1]["type"] == "portfolio_summary"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_api.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.api'`

- [ ] **Step 3: Implement `backend/app/api.py`**

```python
import json
from datetime import date
from typing import Iterator

import httpx
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.concurrency import iterate_in_threadpool

from . import store, strategies
from .data import edgar, prices
from .llm import LLM, LLMError, ParleyLLM
from .pipeline import run_research
from .portfolio import run_portfolio

app = FastAPI(title="Investment Research Agent")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])


def get_llm() -> LLM:
    try:
        return ParleyLLM()
    except LLMError as exc:
        raise HTTPException(500, str(exc)) from exc


def _sse(events: Iterator[dict]) -> StreamingResponse:
    async def stream():
        async for ev in iterate_in_threadpool(events):
            yield f"data: {json.dumps(ev)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _check_ticker(ticker: str) -> str:
    try:
        return edgar.resolve_ticker(ticker)["ticker"]
    except edgar.UnknownTicker as exc:
        raise HTTPException(400, str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"SEC lookup failed: {exc}") from exc


def _check_run_args(strategy_id: str, as_of: date | None) -> str | None:
    if strategies.get_strategy(strategy_id) is None:
        raise HTTPException(400, f"Unknown strategy '{strategy_id}'")
    if as_of and as_of > date.today():
        raise HTTPException(400, "as_of cannot be in the future")
    return as_of.isoformat() if as_of else None


class ResearchRequest(BaseModel):
    ticker: str
    strategy_id: str
    as_of: date | None = None


class StrategyUpdate(BaseModel):
    rules: list[str]
    description: str | None = None


class Holding(BaseModel):
    ticker: str
    shares: float | None = None


class PortfolioBody(BaseModel):
    holdings: list[Holding]


class PortfolioRunRequest(BaseModel):
    strategy_id: str
    as_of: date | None = None


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/strategies")
def list_strategies():
    return strategies.list_strategies()


@app.put("/api/strategies/{sid}")
def update_strategy(sid: str, body: StrategyUpdate):
    s = strategies.update_strategy(sid, body.rules, body.description)
    if s is None:
        raise HTTPException(404, "Unknown strategy")
    return s


@app.post("/api/research")
def research(req: ResearchRequest, llm: LLM = Depends(get_llm)):
    as_of = _check_run_args(req.strategy_id, req.as_of)
    ticker = _check_ticker(req.ticker)
    return _sse(run_research(ticker, req.strategy_id, as_of, llm=llm))


@app.get("/api/memos")
def list_memos():
    return store.list_memos()


@app.get("/api/memos/{memo_id}")
def get_memo(memo_id: str):
    rec = store.get_memo(memo_id)
    if rec is None:
        raise HTTPException(404, "Memo not found")
    return rec


@app.get("/api/sentiment/{memo_id}")
def get_sentiment(memo_id: str):
    return get_memo(memo_id)["sentiment"]


@app.get("/api/prices/{ticker}")
def get_prices(ticker: str, as_of: date | None = None):
    return prices.get_price_history(_check_ticker(ticker), (as_of or date.today()).isoformat())


@app.get("/api/portfolio")
def get_portfolio():
    return {"holdings": store.get_holdings()}


@app.put("/api/portfolio")
def put_portfolio(body: PortfolioBody):
    unknown = []
    for h in body.holdings:
        try:
            edgar.resolve_ticker(h.ticker)
        except edgar.UnknownTicker:
            unknown.append(h.ticker)
    if unknown:
        raise HTTPException(400, f"Unknown tickers: {', '.join(unknown)}")
    store.set_holdings([h.model_dump() for h in body.holdings])
    return get_portfolio()


@app.post("/api/portfolio/run")
def portfolio_run(req: PortfolioRunRequest, llm: LLM = Depends(get_llm)):
    as_of = _check_run_args(req.strategy_id, req.as_of)
    tickers = [h["ticker"] for h in store.get_holdings()]
    if not tickers:
        raise HTTPException(400, "Portfolio is empty. Add holdings first.")
    return _sse(run_portfolio(tickers, req.strategy_id, as_of, llm=llm))
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest -q`
Expected: all tests pass.

- [ ] **Step 5: Live check**

```bash
uv run uvicorn app.api:app --port 8000
```

In a second terminal:

```bash
curl -N -X POST localhost:8000/api/research -H 'Content-Type: application/json' -d '{"ticker":"MSFT","strategy_id":"growth"}'
```

Expected: `data: {...}` lines appear progressively (not all at once at the end), ending in a `memo` event. Stop the server afterwards.

- [ ] **Step 6: Commit**

```bash
git add backend/app/api.py backend/tests/test_api.py
git commit -m "feat: FastAPI routes with SSE streaming for research and portfolio runs"
```

---

### Task 13: Frontend scaffold and Research page

**Files:**
- Create: `frontend/package.json`, `frontend/tsconfig.json`, `frontend/vite.config.ts`, `frontend/index.html`, `frontend/src/main.tsx`, `frontend/src/App.tsx`, `frontend/src/api.ts`, `frontend/src/index.css`, `frontend/src/pages/ResearchPage.tsx`, `frontend/src/components/MemoView.tsx`, `frontend/src/components/TraceLog.tsx`, `frontend/src/components/Charts.tsx`, `frontend/src/components/StanceBadge.tsx`
- Placeholder pages created here and filled in Task 14: `frontend/src/pages/PortfolioPage.tsx`, `frontend/src/pages/StrategiesPage.tsx`

**Interfaces:**
- Consumes: the HTTP contract from Task 12.
- Produces (`src/api.ts`): TypeScript types `Stance, Claim, RuleCheck, AnalystReport, Memo, Verdict, Evidence, MemoRecord, MemoSummary, Strategy, Holding, StepEvent, MemoEvent, ErrorEvent, PortfolioRow, PortfolioSummaryEvent, RunEvent`; functions `getJSON<T>(path)`, `putJSON<T>(path, body)`, `streamEvents(path, body, onEvent)`.
- Produces components: `<StanceBadge stance />`, `<TraceLog steps />`, `<PriceChart data />`, `<SentimentChart data />`, `<MemoView record />`.

- [ ] **Step 1: Create the project files and install dependencies**

`frontend/package.json`:

```json
{
  "name": "investment-research-frontend",
  "private": true,
  "version": "0.1.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc && vite build",
    "typecheck": "tsc"
  }
}
```

```bash
cd /Users/peter/repos/investment-research-agent/frontend
npm install react react-dom react-router-dom recharts
npm install -D vite @vitejs/plugin-react typescript @types/react @types/react-dom
```

`frontend/tsconfig.json`:

```json
{
  "compilerOptions": {
    "target": "ES2022",
    "lib": ["ES2022", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "moduleResolution": "bundler",
    "jsx": "react-jsx",
    "strict": true,
    "noEmit": true,
    "skipLibCheck": true,
    "isolatedModules": true,
    "types": ["vite/client"]
  },
  "include": ["src"]
}
```

`frontend/vite.config.ts`:

```ts
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: true } } },
});
```

`frontend/index.html`:

```html
<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Research Desk</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
```

- [ ] **Step 2: Write the API client `frontend/src/api.ts`**

```ts
export type Stance = "Bullish" | "Neutral" | "Bearish";
export interface Claim { text: string; evidence_ids: string[] }
export interface RuleCheck { rule: string; result: "pass" | "fail" | "unknown"; evidence_ids: string[] }
export interface AnalystReport { summary: string; claims: Claim[]; signal: number; insufficient_data: boolean; rules: RuleCheck[] }
export interface Memo {
  stance: Stance; confidence: number; thesis: string; bull_case: string; bear_case: string;
  risks: string[]; strategy_fit_summary: string; claims: Claim[];
}
export interface Verdict { index: number; text: string; evidence_ids: string[]; verdict: "supported" | "partially" | "unsupported"; reason: string }
export interface Evidence { id: string; kind: string; title: string; content: string; date?: string | null; url?: string | null }
export interface TraceTotals { llm_calls: number; input_tokens: number; output_tokens: number; cost_usd: number; llm_seconds: number; tool_calls: number }
export interface MemoRecord {
  id: string; ticker: string; company: string; strategy_id: string; strategy_name: string; as_of: string; created_at: string;
  stance: Stance; confidence: number; faithfulness: number; low_reliability: boolean; memo: Memo;
  analysts: Record<string, AnalystReport>;
  verification: { verdicts: Verdict[]; faithfulness: number; unsupported_rate: number; low_reliability: boolean };
  sentiment: { mean: number | null; n: number; trend: { date: string; score: number; n: number }[] };
  price_series: { date: string; close: number }[];
  evidence: Evidence[];
  trace: { totals: TraceTotals; tool_calls: { tool: string; input: Record<string, unknown> }[] };
  gaps: string[]; disclaimer: string; duration_s: number;
}
export interface MemoSummary { id: string; ticker: string; strategy_id: string; as_of: string; created_at: string; stance: Stance | null; faithfulness: number | null }
export interface Strategy { id: string; name: string; description: string; rules: string[] }
export interface Holding { ticker: string; shares: number | null }

export interface StepEvent { type: "step"; step: string; status: "running" | "done"; detail: string; ticker?: string }
export interface MemoEvent { type: "memo"; memo_id: string; record: MemoRecord }
export interface ErrorEvent { type: "error"; message: string; ticker?: string }
export interface PortfolioRow {
  type: "portfolio_row"; ticker: string; memo_id?: string; stance?: Stance; confidence?: number;
  faithfulness?: number; low_reliability?: boolean; thesis?: string; error?: string;
}
export interface PortfolioSummaryEvent { type: "portfolio_summary"; summary: string; flagged: { ticker: string; reason: string }[] }
export type RunEvent = StepEvent | MemoEvent | ErrorEvent | PortfolioRow | PortfolioSummaryEvent;

async function errorText(res: Response): Promise<string> {
  const text = await res.text();
  try { return JSON.parse(text).detail ?? text; } catch { return text || res.statusText; }
}

export async function getJSON<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) throw new Error(await errorText(res));
  return res.json();
}

export async function putJSON<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(path, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) throw new Error(await errorText(res));
  return res.json();
}

/** POST and read a Server-Sent Events stream of `data: <json>` messages. */
export async function streamEvents(path: string, body: unknown, onEvent: (e: RunEvent) => void): Promise<void> {
  const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok || !res.body) throw new Error(await errorText(res));
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const messages = buffer.split(/\r?\n\r?\n/);
    buffer = messages.pop() ?? "";
    for (const msg of messages) {
      const data = msg.split(/\r?\n/).filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trimStart()).join("\n");
      if (data) onEvent(JSON.parse(data) as RunEvent);
    }
  }
}
```

- [ ] **Step 3: Write the shared components**

`frontend/src/components/StanceBadge.tsx`:

```tsx
import type { Stance } from "../api";

export default function StanceBadge({ stance }: { stance: Stance | null | undefined }) {
  if (!stance) return <span className="badge">—</span>;
  return <span className={`badge badge-${stance.toLowerCase()}`}>{stance}</span>;
}
```

`frontend/src/components/TraceLog.tsx`:

```tsx
import type { StepEvent } from "../api";

export default function TraceLog({ steps }: { steps: StepEvent[] }) {
  if (!steps.length) return null;
  return (
    <ol className="trace">
      {steps.map((s, i) => (
        <li key={i} className={`trace-${s.status}`}>
          <span className="trace-icon">{s.status === "done" ? "✓" : "…"}</span>
          <strong>{s.ticker ? `${s.ticker} · ` : ""}{s.step}</strong> {s.detail}
        </li>
      ))}
    </ol>
  );
}
```

`frontend/src/components/Charts.tsx`:

```tsx
import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export function PriceChart({ data }: { data: { date: string; close: number }[] }) {
  if (!data.length) return <p className="muted">No price data.</p>;
  return (
    <ResponsiveContainer width="100%" height={220}>
      <LineChart data={data}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
        <XAxis dataKey="date" minTickGap={40} fontSize={11} />
        <YAxis domain={["auto", "auto"]} fontSize={11} width={50} />
        <Tooltip />
        <Line type="monotone" dataKey="close" stroke="#2563eb" dot={false} strokeWidth={2} />
      </LineChart>
    </ResponsiveContainer>
  );
}

export function SentimentChart({ data }: { data: { date: string; score: number; n: number }[] }) {
  if (!data.length) return <p className="muted">No scored news.</p>;
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
        <XAxis dataKey="date" minTickGap={30} fontSize={11} />
        <YAxis domain={[-1, 1]} fontSize={11} width={40} />
        <ReferenceLine y={0} stroke="#9ca3af" />
        <Tooltip />
        <Bar dataKey="score" fill="#7c3aed" />
      </BarChart>
    </ResponsiveContainer>
  );
}
```

`frontend/src/components/MemoView.tsx`:

```tsx
import { useState } from "react";
import type { Evidence, MemoRecord } from "../api";
import { PriceChart, SentimentChart } from "./Charts";
import StanceBadge from "./StanceBadge";

const VERDICT_ICON = { supported: "✓", partially: "◐", unsupported: "⚠" } as const;

export default function MemoView({ record }: { record: MemoRecord }) {
  const [open, setOpen] = useState<Evidence | null>(null);
  const evidence = new Map(record.evidence.map((e) => [e.id, e]));
  const m = record.memo;
  const t = record.trace.totals;
  const rules = record.analysts.strategy?.rules ?? [];

  const chip = (id: string) => (
    <button key={id} className="chip" onClick={() => setOpen(evidence.get(id) ?? null)}>{id}</button>
  );

  return (
    <article className="memo">
      <header className="memo-head">
        <div>
          <h2>{record.ticker} <span className="muted">· {record.company}</span></h2>
          <p className="muted">{record.strategy_name} strategy · as of {record.as_of}</p>
        </div>
        <div className="memo-scores">
          <StanceBadge stance={m.stance} />
          <span title="How strong and consistent the evidence is">{Math.round(m.confidence * 100)}% confidence</span>
          <span title="Share of claims the verifier found supported by their cited sources">
            {Math.round(record.faithfulness * 100)}% claims verified
          </span>
        </div>
      </header>

      {record.low_reliability && (
        <div className="banner warn">Low reliability: more than 30% of this memo's claims could not be verified against sources. Treat with caution.</div>
      )}
      {record.gaps.length > 0 && <div className="banner info">Missing data: {record.gaps.join("; ")}</div>}

      <section><h3>Thesis</h3><p>{m.thesis}</p></section>
      <div className="two-col">
        <section><h3>Bull case</h3><p>{m.bull_case}</p></section>
        <section><h3>Bear case</h3><p>{m.bear_case}</p></section>
      </div>
      <section><h3>Risks</h3><ul>{m.risks.map((r, i) => <li key={i}>{r}</li>)}</ul></section>

      <section>
        <h3>Strategy fit</h3>
        <p>{m.strategy_fit_summary}</p>
        {rules.length > 0 && (
          <table className="rules">
            <tbody>
              {rules.map((r, i) => (
                <tr key={i}><td className={`rule-${r.result}`}>{r.result}</td><td>{r.rule}</td><td>{r.evidence_ids.map(chip)}</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <div className="two-col">
        <section><h3>Price (1 year)</h3><PriceChart data={record.price_series} /></section>
        <section>
          <h3>News sentiment{record.sentiment.mean !== null && ` (mean ${record.sentiment.mean.toFixed(2)})`}</h3>
          <SentimentChart data={record.sentiment.trend} />
        </section>
      </div>

      <section>
        <h3>Claims and sources</h3>
        <ul className="claims">
          {record.verification.verdicts.map((v) => (
            <li key={v.index} className={`claim-${v.verdict}`} title={v.reason}>
              <span className="verdict">{VERDICT_ICON[v.verdict]}</span> {v.text} {v.evidence_ids.map(chip)}
            </li>
          ))}
        </ul>
      </section>

      {open && (
        <aside className="evidence-panel">
          <button className="close" onClick={() => setOpen(null)}>×</button>
          <p className="muted">{open.id}{open.date ? ` · ${open.date}` : ""}</p>
          <h4>{open.title}</h4>
          <p className="evidence-content">{open.content}</p>
          {open.url && <a href={open.url} target="_blank" rel="noreferrer">Open source ↗</a>}
        </aside>
      )}

      <footer className="memo-foot">
        <p>{record.disclaimer}</p>
        <p className="muted">
          {record.duration_s}s · {t.llm_calls} model calls · {t.tool_calls} follow-up lookups ·
          {" "}{(t.input_tokens + t.output_tokens).toLocaleString()} tokens · ~${t.cost_usd.toFixed(3)} at list price
        </p>
      </footer>
    </article>
  );
}
```

- [ ] **Step 4: Write the Research page, app shell and placeholder pages**

`frontend/src/pages/ResearchPage.tsx`:

```tsx
import { FormEvent, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { getJSON, streamEvents, type MemoRecord, type MemoSummary, type StepEvent, type Strategy } from "../api";
import MemoView from "../components/MemoView";
import StanceBadge from "../components/StanceBadge";
import TraceLog from "../components/TraceLog";

export default function ResearchPage() {
  const [params, setParams] = useSearchParams();
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [ticker, setTicker] = useState("AAPL");
  const [strategyId, setStrategyId] = useState("value");
  const [asOf, setAsOf] = useState("");
  const [steps, setSteps] = useState<StepEvent[]>([]);
  const [record, setRecord] = useState<MemoRecord | null>(null);
  const [history, setHistory] = useState<MemoSummary[]>([]);
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);

  const refreshHistory = () => getJSON<MemoSummary[]>("/api/memos").then(setHistory).catch(() => undefined);

  useEffect(() => {
    getJSON<Strategy[]>("/api/strategies").then(setStrategies).catch((e) => setError(String(e)));
    refreshHistory();
  }, []);

  useEffect(() => {
    const id = params.get("memo");
    if (id && id !== record?.id) {
      getJSON<MemoRecord>(`/api/memos/${id}`).then((r) => { setRecord(r); setSteps([]); }).catch((e) => setError(String(e)));
    }
  }, [params]); // eslint-disable-line react-hooks/exhaustive-deps

  async function run(e: FormEvent) {
    e.preventDefault();
    setRunning(true); setSteps([]); setRecord(null); setError("");
    try {
      await streamEvents("/api/research", { ticker, strategy_id: strategyId, as_of: asOf || null }, (ev) => {
        if (ev.type === "step") setSteps((s) => [...s, ev]);
        else if (ev.type === "memo") { setRecord(ev.record); setParams({ memo: ev.memo_id }, { replace: true }); }
        else if (ev.type === "error") setError(ev.message);
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
      refreshHistory();
    }
  }

  return (
    <div className="layout">
      <aside className="sidebar">
        <h3>Past memos</h3>
        <ul className="history">
          {history.map((h) => (
            <li key={h.id}>
              <button onClick={() => setParams({ memo: h.id })} className={h.id === record?.id ? "active" : ""}>
                <strong>{h.ticker}</strong> <StanceBadge stance={h.stance} />
                <span className="muted"> {h.strategy_id} · {h.as_of}</span>
              </button>
            </li>
          ))}
        </ul>
      </aside>
      <main>
        <form className="run-form" onSubmit={run}>
          <input value={ticker} onChange={(e) => setTicker(e.target.value.toUpperCase())} placeholder="Ticker" required />
          <select value={strategyId} onChange={(e) => setStrategyId(e.target.value)}>
            {strategies.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} title="Optional: research as of a past date" />
          <button type="submit" disabled={running}>{running ? "Researching…" : "Research"}</button>
        </form>
        {error && <div className="banner error">{error}</div>}
        <TraceLog steps={steps} />
        {record && <MemoView record={record} />}
      </main>
    </div>
  );
}
```

`frontend/src/pages/PortfolioPage.tsx` (placeholder, replaced in Task 14):

```tsx
export default function PortfolioPage() {
  return <main><p>Portfolio coming soon.</p></main>;
}
```

`frontend/src/pages/StrategiesPage.tsx` (placeholder, replaced in Task 14):

```tsx
export default function StrategiesPage() {
  return <main><p>Strategies coming soon.</p></main>;
}
```

`frontend/src/App.tsx`:

```tsx
import { NavLink, Route, Routes } from "react-router-dom";
import PortfolioPage from "./pages/PortfolioPage";
import ResearchPage from "./pages/ResearchPage";
import StrategiesPage from "./pages/StrategiesPage";

export default function App() {
  return (
    <>
      <nav className="topnav">
        <span className="brand">Research Desk</span>
        <NavLink to="/" end>Research</NavLink>
        <NavLink to="/portfolio">Portfolio</NavLink>
        <NavLink to="/strategies">Strategies</NavLink>
      </nav>
      <Routes>
        <Route path="/" element={<ResearchPage />} />
        <Route path="/portfolio" element={<PortfolioPage />} />
        <Route path="/strategies" element={<StrategiesPage />} />
      </Routes>
    </>
  );
}
```

`frontend/src/main.tsx`:

```tsx
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import "./index.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter><App /></BrowserRouter>
  </StrictMode>,
);
```

`frontend/src/index.css`:

```css
:root { --bg: #f8fafc; --card: #ffffff; --text: #0f172a; --muted: #64748b; --line: #e2e8f0; --accent: #2563eb;
  --bull: #15803d; --bear: #b91c1c; --neutral: #a16207; font-family: system-ui, -apple-system, sans-serif; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); }
.topnav { display: flex; gap: 20px; align-items: center; padding: 12px 24px; background: var(--card); border-bottom: 1px solid var(--line); }
.topnav .brand { font-weight: 700; margin-right: 12px; }
.topnav a { color: var(--muted); text-decoration: none; }
.topnav a.active { color: var(--accent); font-weight: 600; }
main { padding: 24px; max-width: 1100px; width: 100%; }
.layout { display: flex; }
.sidebar { width: 260px; padding: 24px 12px; border-right: 1px solid var(--line); min-height: calc(100vh - 50px); }
.history { list-style: none; padding: 0; margin: 0; }
.history button { width: 100%; text-align: left; background: none; border: none; padding: 8px; border-radius: 6px; cursor: pointer; }
.history button.active, .history button:hover { background: #eef2ff; }
.run-form { display: flex; gap: 8px; margin-bottom: 16px; flex-wrap: wrap; }
input, select, textarea, button { font: inherit; padding: 8px 10px; border: 1px solid var(--line); border-radius: 6px; background: var(--card); }
button[type="submit"], .primary { background: var(--accent); color: white; border-color: var(--accent); cursor: pointer; }
button:disabled { opacity: 0.6; cursor: wait; }
.muted { color: var(--muted); }
.banner { padding: 10px 14px; border-radius: 6px; margin: 12px 0; }
.banner.error { background: #fee2e2; color: var(--bear); }
.banner.warn { background: #fef3c7; color: #92400e; }
.banner.info { background: #e0f2fe; color: #075985; }
.trace { list-style: none; padding: 12px 16px; background: var(--card); border: 1px solid var(--line); border-radius: 8px; font-size: 14px; }
.trace li { padding: 3px 0; }
.trace-running { color: var(--muted); }
.trace-icon { display: inline-block; width: 18px; }
.memo { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 24px; position: relative; }
.memo-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; }
.memo-head h2 { margin: 0; }
.memo-scores { display: flex; gap: 14px; align-items: center; font-size: 14px; }
.badge { padding: 3px 10px; border-radius: 999px; font-size: 13px; font-weight: 600; background: #f1f5f9; }
.badge-bullish { background: #dcfce7; color: var(--bull); }
.badge-bearish { background: #fee2e2; color: var(--bear); }
.badge-neutral { background: #fef9c3; color: var(--neutral); }
.two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
h3 { margin: 20px 0 8px; font-size: 16px; }
.chip { font-size: 11px; padding: 1px 6px; margin-left: 4px; border-radius: 4px; background: #eef2ff; color: var(--accent); border: none; cursor: pointer; }
.claims { list-style: none; padding: 0; }
.claims li { padding: 6px 0; border-bottom: 1px solid var(--line); }
.verdict { display: inline-block; width: 20px; }
.claim-supported .verdict { color: var(--bull); }
.claim-partially .verdict { color: var(--neutral); }
.claim-unsupported { background: #fff7ed; }
.claim-unsupported .verdict { color: var(--bear); }
.rules { border-collapse: collapse; width: 100%; font-size: 14px; }
.rules td { padding: 6px 8px; border-bottom: 1px solid var(--line); }
.rule-pass { color: var(--bull); font-weight: 600; }
.rule-fail { color: var(--bear); font-weight: 600; }
.rule-unknown { color: var(--muted); font-weight: 600; }
.evidence-panel { position: fixed; right: 24px; top: 80px; width: 380px; max-height: 70vh; overflow: auto; background: var(--card);
  border: 1px solid var(--line); border-radius: 10px; padding: 16px; box-shadow: 0 10px 30px rgba(0,0,0,0.12); }
.evidence-panel .close { position: absolute; right: 8px; top: 8px; border: none; font-size: 18px; cursor: pointer; }
.evidence-content { white-space: pre-wrap; font-size: 14px; }
.memo-foot { margin-top: 24px; font-size: 13px; border-top: 1px solid var(--line); padding-top: 12px; }
table.grid { width: 100%; border-collapse: collapse; background: var(--card); }
table.grid th, table.grid td { text-align: left; padding: 8px; border-bottom: 1px solid var(--line); font-size: 14px; }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 16px; margin: 16px 0; }
```

- [ ] **Step 5: Typecheck and build**

Run: `cd frontend && npm run build`
Expected: no TypeScript errors; `dist/` built.

- [ ] **Step 6: Run both servers and check in a browser**

Terminal 1: `cd backend && uv run uvicorn app.api:app --reload --port 8000`
Terminal 2: `cd frontend && npm run dev`

Open `http://localhost:5173`, research `AAPL` with Value. Check:
- trace lines appear one by one while it runs
- the memo renders with a stance badge and percentages
- clicking a citation chip opens the evidence panel
- both charts render
- the memo appears under "Past memos" and reopens on click
- an unknown ticker (`ZZZZ`) shows a red error banner

- [ ] **Step 7: Commit**

```bash
cd /Users/peter/repos/investment-research-agent
git add frontend/package.json frontend/package-lock.json frontend/tsconfig.json frontend/vite.config.ts frontend/index.html frontend/src
git commit -m "feat: React frontend with streaming research page and cited memo view"
```

---

### Task 14: Portfolio and Strategies pages

**Files:**
- Modify (replace placeholders): `frontend/src/pages/PortfolioPage.tsx`, `frontend/src/pages/StrategiesPage.tsx`

**Interfaces:**
- Consumes: `getJSON`, `putJSON`, `streamEvents`, `Holding`, `Strategy`, `PortfolioRow`, `PortfolioSummaryEvent`, `StepEvent`, `StanceBadge`; endpoints `/api/portfolio`, `/api/portfolio/run`, `/api/strategies`.

- [ ] **Step 1: Implement `frontend/src/pages/PortfolioPage.tsx`**

```tsx
import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getJSON, putJSON, streamEvents, type Holding, type PortfolioRow, type PortfolioSummaryEvent, type StepEvent, type Strategy } from "../api";
import StanceBadge from "../components/StanceBadge";

function parseHoldings(text: string): Holding[] {
  return text.split(/[\n,]+/).map((s) => s.trim()).filter(Boolean).map((line) => {
    const [ticker, shares] = line.split(/\s+/);
    return { ticker: ticker.toUpperCase(), shares: shares ? Number(shares) : null };
  });
}

export default function PortfolioPage() {
  const [text, setText] = useState("");
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [strategyId, setStrategyId] = useState("value");
  const [rows, setRows] = useState<Record<string, PortfolioRow>>({});
  const [progress, setProgress] = useState<Record<string, string>>({});
  const [summary, setSummary] = useState<PortfolioSummaryEvent | null>(null);
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);

  useEffect(() => {
    getJSON<{ holdings: Holding[] }>("/api/portfolio")
      .then((p) => setText(p.holdings.map((h) => (h.shares ? `${h.ticker} ${h.shares}` : h.ticker)).join("\n")));
    getJSON<Strategy[]>("/api/strategies").then(setStrategies);
  }, []);

  async function save() {
    await putJSON("/api/portfolio", { holdings: parseHoldings(text) });
  }

  async function run(e: FormEvent) {
    e.preventDefault();
    setError(""); setRows({}); setProgress({}); setSummary(null); setRunning(true);
    try {
      await save();
      await streamEvents("/api/portfolio/run", { strategy_id: strategyId }, (ev) => {
        if (ev.type === "step" && (ev as StepEvent).ticker) setProgress((p) => ({ ...p, [ev.ticker!]: `${ev.step}: ${ev.detail}` }));
        else if (ev.type === "portfolio_row") setRows((r) => ({ ...r, [ev.ticker]: ev }));
        else if (ev.type === "portfolio_summary") setSummary(ev);
        else if (ev.type === "error") setError(ev.message);
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  }

  const tickers = parseHoldings(text).map((h) => h.ticker);
  return (
    <main>
      <h2>Portfolio</h2>
      <form onSubmit={run} className="card">
        <label className="muted">Holdings: one per line, optional share count (e.g. <code>AAPL 10</code>)</label>
        <textarea rows={6} style={{ width: "100%", marginTop: 8 }} value={text} onChange={(e) => setText(e.target.value)} />
        <div className="run-form" style={{ marginTop: 8 }}>
          <select value={strategyId} onChange={(e) => setStrategyId(e.target.value)}>
            {strategies.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <button type="button" onClick={() => save().catch((e) => setError(String(e)))}>Save holdings</button>
          <button type="submit" disabled={running}>{running ? "Researching portfolio…" : "Research all holdings"}</button>
        </div>
      </form>
      {error && <div className="banner error">{error}</div>}
      {summary && (
        <div className="card">
          <h3>Summary</h3>
          <p>{summary.summary}</p>
          {summary.flagged.length > 0 && <ul>{summary.flagged.map((f) => <li key={f.ticker}><strong>{f.ticker}</strong>: {f.reason}</li>)}</ul>}
        </div>
      )}
      <table className="grid">
        <thead><tr><th>Ticker</th><th>Stance</th><th>Confidence</th><th>Verified</th><th>Thesis / status</th></tr></thead>
        <tbody>
          {tickers.map((t) => {
            const r = rows[t];
            return (
              <tr key={t}>
                <td>{r?.memo_id ? <Link to={`/?memo=${r.memo_id}`}>{t}</Link> : t}</td>
                <td><StanceBadge stance={r?.stance} /></td>
                <td>{r?.confidence !== undefined ? `${Math.round(r.confidence * 100)}%` : ""}</td>
                <td>{r?.faithfulness !== undefined ? `${Math.round(r.faithfulness * 100)}%${r.low_reliability ? " ⚠" : ""}` : ""}</td>
                <td className={r?.error ? "rule-fail" : r ? "" : "muted"}>{r?.error ?? r?.thesis ?? progress[t] ?? (running ? "queued" : "")}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </main>
  );
}
```

- [ ] **Step 2: Implement `frontend/src/pages/StrategiesPage.tsx`**

```tsx
import { useEffect, useState } from "react";
import { getJSON, putJSON, type Strategy } from "../api";

export default function StrategiesPage() {
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    getJSON<Strategy[]>("/api/strategies").then((list) => {
      setStrategies(list);
      setDrafts(Object.fromEntries(list.map((s) => [s.id, s.rules.join("\n")])));
    }).catch((e) => setError(String(e)));
  }, []);

  async function save(id: string) {
    try {
      const updated = await putJSON<Strategy>(`/api/strategies/${id}`, { rules: drafts[id].split("\n") });
      setStrategies((list) => list.map((s) => (s.id === id ? updated : s)));
      setSaved(id);
    } catch (e) {
      setError(String(e));
    }
  }

  return (
    <main>
      <h2>Strategies</h2>
      <p className="muted">The Strategy Fit analyst checks each stock against these rules, one per line, in plain English.</p>
      {error && <div className="banner error">{error}</div>}
      {strategies.map((s) => (
        <div className="card" key={s.id}>
          <h3>{s.name}</h3>
          <p className="muted">{s.description}</p>
          <textarea rows={5} style={{ width: "100%" }} value={drafts[s.id] ?? ""}
            onChange={(e) => { setDrafts({ ...drafts, [s.id]: e.target.value }); setSaved(""); }} />
          <button className="primary" onClick={() => save(s.id)}>Save</button>
          {saved === s.id && <span className="muted"> Saved.</span>}
        </div>
      ))}
    </main>
  );
}
```

- [ ] **Step 3: Typecheck**

Run: `cd frontend && npm run typecheck`
Expected: no errors.

- [ ] **Step 4: Browser check (both servers running)**

On `/portfolio` enter `AAPL 10`, `MSFT 5` and `KO`, choose Dividend, and run. Check:
- each row shows live progress, then a stance
- a summary card appears at the end
- clicking a ticker opens its memo on the Research page

On `/strategies`, edit a Growth rule, save, and reload: the change persists.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/pages/PortfolioPage.tsx frontend/src/pages/StrategiesPage.tsx
git commit -m "feat: portfolio and strategies pages"
```

---

### Task 15: Evaluation Layer 2: sentiment accuracy

**Files:**
- Create: `eval/common.py`, `eval/run_sentiment.py`
- Output: `eval/results/sentiment_predictions.csv`, `eval/results/sentiment_metrics.csv`, `eval/results/sentiment_accuracy.png`

**Interfaces:**
- Consumes: `app.agents.sentiment.score_texts`, `app.llm.ParleyLLM`, `app.llm.Trace`, `app.config.get_settings`.
- Produces (`eval/common.py`): `EVAL_DIR, DATA_DIR, RESULTS_DIR, LABELS_DIR, RUNS_PATH`, `AS_OF_DATES = ["2026-05-15", "2026-06-15", "2026-07-15", "2026-08-14"]`, `load_tickers() -> list[dict]`, `read_jsonl(path) -> list[dict]`, `append_jsonl(path, obj)`, `forward_returns(ticker, as_of) -> dict` (`{ret_1m, ret_3m, above_200dma}` using trading-day offsets 21/63; eval-only, deliberately reads prices after `as_of`).

All eval scripts run from `backend/` with the eval dependency group: `uv run --group eval python ../eval/<script>.py`.

- [ ] **Step 1: Create `eval/common.py`**

```python
"""Shared helpers for evaluation scripts. Run scripts from backend/:
    uv run --group eval python ../eval/<script>.py
"""
import csv
import json
from datetime import date, timedelta
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
DATA_DIR, RESULTS_DIR, LABELS_DIR = EVAL_DIR / "data", EVAL_DIR / "results", EVAL_DIR / "labels"
for d in (DATA_DIR, RESULTS_DIR, LABELS_DIR):
    d.mkdir(exist_ok=True)
RUNS_PATH = RESULTS_DIR / "runs.jsonl"

# As recent as possible while leaving a full 3-month (63 trading day) window before today (2026-11-30).
AS_OF_DATES = ["2026-05-15", "2026-06-15", "2026-07-15", "2026-08-14"]


def load_tickers() -> list[dict]:
    with open(EVAL_DIR / "tickers.csv") as f:
        return list(csv.DictReader(f))


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def append_jsonl(path: Path, obj: dict) -> None:
    with open(path, "a") as f:
        f.write(json.dumps(obj) + "\n")


def forward_returns(ticker: str, as_of: str) -> dict:
    """Eval-only: looks AFTER as_of on purpose, to score predictions. Never import this into app code."""
    from app.data.prices import _download

    start = date.fromisoformat(as_of) - timedelta(days=320)
    rows = _download(ticker, start, date.fromisoformat(as_of) + timedelta(days=110))
    idx = max((i for i, r in enumerate(rows) if r["date"] <= as_of), default=None)
    if idx is None:
        return {"ret_1m": None, "ret_3m": None, "above_200dma": None}

    def fwd(n: int):
        return rows[idx + n]["close"] / rows[idx]["close"] - 1 if idx + n < len(rows) else None

    closes = [r["close"] for r in rows[: idx + 1]]
    above = closes[-1] > sum(closes[-200:]) / 200 if len(closes) >= 200 else None
    return {"ret_1m": fwd(21), "ret_3m": fwd(63), "above_200dma": above}
```

- [ ] **Step 2: Create `eval/run_sentiment.py`**

```python
"""Layer 2: sentiment accuracy on Financial PhraseBank (sentences_allagree).

Compares our LLM scorer (FAST_MODEL) with VADER, the Loughran-McDonald lexicon and FinBERT.
Thresholds below are fixed BEFORE looking at results.
"""
import io
import random
import sys
import time
import zipfile
from pathlib import Path

import httpx
import matplotlib.pyplot as plt
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA_DIR, RESULTS_DIR  # noqa: E402

PHRASEBANK_URL = "https://huggingface.co/datasets/takala/financial_phrasebank/resolve/main/data/FinancialPhraseBank-v1.0.zip"
LLM_THRESHOLD, VADER_THRESHOLD = 0.15, 0.05
N_SAMPLE, SEED = 500, 42


def load_phrasebank() -> list[tuple[str, str]]:
    zpath = DATA_DIR / "FinancialPhraseBank-v1.0.zip"
    if not zpath.exists():
        zpath.write_bytes(httpx.get(PHRASEBANK_URL, follow_redirects=True, timeout=60).content)
    with zipfile.ZipFile(zpath) as z:
        name = next(n for n in z.namelist() if n.endswith("Sentences_AllAgree.txt"))
        lines = io.TextIOWrapper(z.open(name), encoding="latin-1").read().splitlines()
    rows = [tuple(line.rsplit("@", 1)) for line in lines if "@" in line]
    random.Random(SEED).shuffle(rows)
    return [(t.strip(), lab.strip()) for t, lab in rows[:N_SAMPLE]]


def to_label(score: float, threshold: float) -> str:
    return "positive" if score > threshold else "negative" if score < -threshold else "neutral"


def run_llm(texts):
    from app.agents.sentiment import score_texts
    from app.config import get_settings
    from app.llm import ParleyLLM, Trace

    trace = Trace()
    scores = score_texts(ParleyLLM(), [(str(i), t) for i, t in enumerate(texts)], model=get_settings().fast_model,
                         trace=trace, subject=None, batch_size=25)
    preds = [to_label(scores[str(i)].score, LLM_THRESHOLD) if str(i) in scores else "neutral" for i in range(len(texts))]
    return preds, trace.totals()["cost_usd"]


def run_vader(texts):
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

    sia = SentimentIntensityAnalyzer()
    return [to_label(sia.polarity_scores(t)["compound"], VADER_THRESHOLD) for t in texts], 0.0


def run_lm(texts):
    import pysentiment2 as ps

    lm = ps.LM()
    return [to_label(lm.get_score(lm.tokenize(t))["Polarity"], 0.0) for t in texts], 0.0


def run_finbert(texts):
    from transformers import pipeline

    clf = pipeline("text-classification", model="ProsusAI/finbert", truncation=True)
    return [r["label"].lower() for r in clf(texts, batch_size=32)], 0.0


def main():
    data = load_phrasebank()
    texts, gold = [t for t, _ in data], [lab for _, lab in data]
    preds_df = pd.DataFrame({"text": texts, "gold": gold})
    metrics = []
    for name, fn in [("LLM (ours)", run_llm), ("VADER", run_vader), ("Loughran-McDonald", run_lm), ("FinBERT", run_finbert)]:
        t0 = time.monotonic()
        preds, cost = fn(texts)
        secs = time.monotonic() - t0
        preds_df[name] = preds
        metrics.append({"system": name, "n": len(texts), "accuracy": accuracy_score(gold, preds),
                        "macro_f1": f1_score(gold, preds, average="macro"), "seconds": round(secs, 1),
                        "seconds_per_1k": round(secs / len(texts) * 1000, 1),
                        "cost_usd_per_1k_list_price": round(cost / len(texts) * 1000, 4)})
        print(metrics[-1])
    preds_df.to_csv(RESULTS_DIR / "sentiment_predictions.csv", index=False)
    m = pd.DataFrame(metrics)
    m.to_csv(RESULTS_DIR / "sentiment_metrics.csv", index=False)
    ax = m.plot.bar(x="system", y=["accuracy", "macro_f1"], rot=0, ylim=(0, 1), figsize=(8, 4),
                    title="Sentiment on Financial PhraseBank (all-agree, n=500)")
    ax.figure.tight_layout()
    ax.figure.savefig(RESULTS_DIR / "sentiment_accuracy.png", dpi=150)


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Run it**

Run: `cd backend && uv run --group eval python ../eval/run_sentiment.py`
Expected: four metric lines printed and three files in `eval/results/`.
- The first run downloads FinBERT (~400 MB) and the PhraseBank zip.
- If the PhraseBank URL returns 404, download `FinancialPhraseBank-v1.0.zip` by hand from the files tab of the `takala/financial_phrasebank` dataset on Hugging Face into `eval/data/`, then rerun.

- [ ] **Step 4: Record the decision**

Look at `sentiment_metrics.csv`.
- If FinBERT beats the LLM scorer on macro-F1 by more than 3 points, note it in the README "Evaluation" section as a finding and a recommended change. Don't swap the production scorer after the freeze.
- Either way, keep the CSV and the chart for the deck.

- [ ] **Step 5: Commit**

```bash
cd /Users/peter/repos/investment-research-agent
git add eval/common.py eval/run_sentiment.py eval/results/sentiment_*
git commit -m "eval: layer 2 sentiment accuracy vs VADER, Loughran-McDonald and FinBERT"
```

---

### Task 16: Evaluation Layer 3: backtest run set, leakage probe, scoring

**Files:**
- Create: `eval/tickers.csv`, `eval/run_backtest.py`, `eval/leakage_probe.py`, `eval/score_backtest.py`
- Output: `eval/results/runs.jsonl`, `eval/results/leakage_probe.csv`, `eval/results/backtest_rows.csv`, `eval/results/backtest_metrics.csv`, `eval/results/impact.csv`, `eval/results/backtest_hit_rates.png`, `eval/results/calibration.png`

**Interfaces:**
- Consumes: `run_research`, `ParleyLLM`, `common.*`.
- Produces: `runs.jsonl` rows `{ticker, as_of, strategy_id, memo_id, stance, confidence, faithfulness, low_reliability, sentiment_mean, cost_usd, duration_s, error}`. These are reused by Task 17.

- [ ] **Step 1: Create `eval/tickers.csv`**

```csv
ticker,sector,size
AAPL,Technology,mega
MSFT,Technology,mega
NVDA,Technology,mega
AMZN,Consumer Discretionary,mega
JPM,Financials,mega
JNJ,Health Care,large
PFE,Health Care,large
XOM,Energy,mega
KO,Consumer Staples,large
PG,Consumer Staples,large
WMT,Consumer Staples,mega
CAT,Industrials,large
NEE,Utilities,large
T,Communication Services,large
DIS,Communication Services,large
PLTR,Technology,large
ETSY,Consumer Discretionary,mid
CELH,Consumer Staples,mid
GME,Consumer Discretionary,meme
AMC,Communication Services,meme
```

- [ ] **Step 2: Create `eval/run_backtest.py` (resumable)**

```python
"""Generate the 80-memo run set (20 tickers x 4 as-of dates). Resumable: skips finished (ticker, as_of) pairs.

    uv run --group eval python ../eval/run_backtest.py --strategy value [--limit 4]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import AS_OF_DATES, RUNS_PATH, append_jsonl, load_tickers, read_jsonl  # noqa: E402

from app.llm import ParleyLLM  # noqa: E402
from app.pipeline import run_research  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--strategy", default="value", help="One fixed strategy for the whole backtest")
    p.add_argument("--limit", type=int, default=None, help="Only run this many new memos (smoke test)")
    a = p.parse_args()

    done = {(r["ticker"], r["as_of"]) for r in read_jsonl(RUNS_PATH) if not r.get("error")}
    todo = [(t["ticker"], d) for d in AS_OF_DATES for t in load_tickers() if (t["ticker"], d) not in done]
    if a.limit:
        todo = todo[: a.limit]
    llm = ParleyLLM()
    for n, (ticker, as_of) in enumerate(todo, 1):
        row = {"ticker": ticker, "as_of": as_of, "strategy_id": a.strategy, "error": None}
        for ev in run_research(ticker, a.strategy, as_of, llm=llm):
            if ev["type"] == "memo":
                r = ev["record"]
                row.update(memo_id=ev["memo_id"], stance=r["stance"], confidence=r["confidence"],
                           faithfulness=r["faithfulness"], low_reliability=r["low_reliability"],
                           sentiment_mean=r["sentiment"]["mean"], cost_usd=r["trace"]["totals"]["cost_usd"],
                           duration_s=r["duration_s"])
            elif ev["type"] == "error":
                row["error"] = ev["message"]
        append_jsonl(RUNS_PATH, row)
        print(f"[{n}/{len(todo)}] {ticker} {as_of}: {row.get('stance') or row['error']}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Smoke-test 2 runs, then launch the full set overnight**

Run: `cd backend && uv run --group eval python ../eval/run_backtest.py --limit 2`
Expected: two lines with stances, and `eval/results/runs.jsonl` has 2 rows.

Then launch the rest in a terminal you can leave open (~80 runs × 1–2 min):

```bash
cd backend && uv run --group eval python ../eval/run_backtest.py
```

If it stops (rate limit, sleep), rerun the same command; it resumes. Failed rows are retried on rerun. Rows with an error stay in the file as a record of failures.

- [ ] **Step 4: Create `eval/leakage_probe.py`**

```python
"""Does the model already know what happened after each as-of date? Ask it with NO data.

    uv run --group eval python ../eval/leakage_probe.py
"""
import sys
from pathlib import Path

import pandas as pd
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import AS_OF_DATES, RESULTS_DIR, forward_returns, load_tickers  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.llm import ParleyLLM, Trace  # noqa: E402


class LeakageGuess(BaseModel):
    knows: bool
    estimated_return_pct: float | None = None
    reasoning: str


def main():
    llm, model = ParleyLLM(), get_settings().strong_model
    rows = []
    for d in AS_OF_DATES:
        for t in load_tickers():
            ticker = t["ticker"]
            g = llm.structured(
                step="leakage_probe", model=model, trace=Trace(),
                system="Answer from memory only. Do not guess: if you do not actually know, set knows=false.",
                user=f"Do you know how {ticker} stock performed in the 3 months after {d}? If you genuinely know, "
                     f"set knows=true and estimate the percentage return over those 3 months.",
                schema=LeakageGuess)
            actual = forward_returns(ticker, d)["ret_3m"]
            flagged = bool(g.knows and g.estimated_return_pct is not None and actual is not None
                           and (g.estimated_return_pct > 0) == (actual > 0)
                           and abs(g.estimated_return_pct - actual * 100) <= 5)
            rows.append({"ticker": ticker, "as_of": d, "knows": g.knows, "estimate_pct": g.estimated_return_pct,
                         "actual_pct": None if actual is None else round(actual * 100, 2), "leak_flag": flagged,
                         "reasoning": g.reasoning})
            print(rows[-1]["ticker"], d, "LEAK" if flagged else "ok")
    pd.DataFrame(rows).to_csv(RESULTS_DIR / "leakage_probe.csv", index=False)


if __name__ == "__main__":
    main()
```

Run: `cd backend && uv run --group eval python ../eval/leakage_probe.py`
Expected: 80 lines, `leakage_probe.csv` written. A high number of `LEAK` flags is itself a finding: report it.

- [ ] **Step 5: Create `eval/score_backtest.py`**

```python
"""Score stances against realized 1m / 3m excess returns over SPY, versus simple baselines.

    uv run --group eval python ../eval/score_backtest.py
"""
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import RESULTS_DIR, RUNS_PATH, forward_returns, read_jsonl  # noqa: E402

RNG = np.random.default_rng(42)


def bootstrap_ci(values: np.ndarray, stat=np.mean, n: int = 2000) -> tuple[float, float]:
    if len(values) < 2:
        return (float("nan"), float("nan"))
    stats = [stat(RNG.choice(values, len(values))) for _ in range(n)]
    return float(np.percentile(stats, 2.5)), float(np.percentile(stats, 97.5))


def hits(stances: pd.Series, excess: pd.Series) -> pd.Series:
    """1 if a directional call was right, 0 if wrong, NaN for Neutral or missing returns."""
    out = pd.Series(np.nan, index=stances.index)
    out[(stances == "Bullish") & excess.notna()] = (excess > 0).astype(float)
    out[(stances == "Bearish") & excess.notna()] = (excess < 0).astype(float)
    return out


def main():
    runs = pd.DataFrame([r for r in read_jsonl(RUNS_PATH) if not r.get("error")])
    runs = runs.drop_duplicates(["ticker", "as_of"], keep="last").reset_index(drop=True)

    spy = {d: forward_returns("SPY", d) for d in runs["as_of"].unique()}
    fr = runs.apply(lambda r: forward_returns(r["ticker"], r["as_of"]), axis=1, result_type="expand")
    runs = pd.concat([runs, fr], axis=1)
    for h in ("1m", "3m"):
        runs[f"excess_{h}"] = runs[f"ret_{h}"] - runs["as_of"].map(lambda d: spy[d][f"ret_{h}"])

    runs["stance_always_bull"] = "Bullish"
    runs["stance_momentum"] = runs["above_200dma"].map({True: "Bullish", False: "Bearish"})
    runs["stance_sentiment"] = runs["sentiment_mean"].map(
        lambda m: None if m is None or pd.isna(m) else "Bullish" if m > 0.1 else "Bearish" if m < -0.1 else "Neutral")

    leak = RESULTS_DIR / "leakage_probe.csv"
    runs["leak_flag"] = False
    if leak.exists():
        flags = pd.read_csv(leak)[["ticker", "as_of", "leak_flag"]]
        runs = runs.drop(columns="leak_flag").merge(flags, on=["ticker", "as_of"], how="left")
        runs["leak_flag"] = runs["leak_flag"].fillna(False).astype(bool)
    runs.to_csv(RESULTS_DIR / "backtest_rows.csv", index=False)

    systems = {"Agent (ours)": "stance", "Always Bullish": "stance_always_bull",
               "Momentum rule": "stance_momentum", "Sentiment-only rule": "stance_sentiment"}
    metrics = []
    for subset_name, df in [("all", runs), ("excluding leak-flagged", runs[~runs["leak_flag"]])]:
        for h in ("1m", "3m"):
            for name, col in systems.items():
                hit = hits(df[col], df[f"excess_{h}"]).dropna()
                bull = df.loc[df[col] == "Bullish", f"excess_{h}"].dropna()
                bear = df.loc[df[col] == "Bearish", f"excess_{h}"].dropna()
                lo, hi = bootstrap_ci(hit.to_numpy())
                metrics.append({
                    "subset": subset_name, "horizon": h, "system": name, "n_calls": len(hit),
                    "coverage": round(len(hit) / max(len(df), 1), 3),
                    "hit_rate": round(hit.mean(), 3) if len(hit) else None, "hit_ci_low": round(lo, 3), "hit_ci_high": round(hi, 3),
                    "mean_excess_bullish": round(bull.mean(), 4) if len(bull) else None,
                    "mean_excess_bearish": round(bear.mean(), 4) if len(bear) else None,
                    "bull_minus_bear": round(bull.mean() - bear.mean(), 4) if len(bull) and len(bear) else None,
                })
    m = pd.DataFrame(metrics)
    m.to_csv(RESULTS_DIR / "backtest_metrics.csv", index=False)
    print(m.to_string())

    main_view = m[(m["subset"] == "all")].pivot(index="system", columns="horizon", values="hit_rate")
    ax = main_view.plot.bar(rot=0, ylim=(0, 1), figsize=(8, 4), title="Directional hit rate vs SPY (Neutral excluded)")
    ax.axhline(0.5, color="grey", linestyle="--")
    ax.figure.tight_layout()
    ax.figure.savefig(RESULTS_DIR / "backtest_hit_rates.png", dpi=150)

    agent = runs[runs["stance"].isin(["Bullish", "Bearish"])].copy()
    agent["hit_3m"] = hits(agent["stance"], agent["excess_3m"])
    agent["conf_bin"] = pd.cut(agent["confidence"], [0, 0.4, 0.6, 0.8, 1.0], include_lowest=True)
    cal = agent.groupby("conf_bin", observed=True)["hit_3m"].agg(["mean", "count"])
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar(cal.index.astype(str), cal["mean"])
    for i, c in enumerate(cal["count"]):
        ax.text(i, 0.02, f"n={c}", ha="center")
    ax.set_ylim(0, 1); ax.set_title("Does confidence track being right? (3m)"); ax.set_ylabel("hit rate")
    fig.tight_layout(); fig.savefig(RESULTS_DIR / "calibration.png", dpi=150)

    impact = {"memos": len(runs), "median_seconds": runs["duration_s"].median(), "mean_seconds": runs["duration_s"].mean(),
              "mean_cost_usd_list_price": runs["cost_usd"].mean(), "total_cost_usd_list_price": runs["cost_usd"].sum(),
              "est_seconds_10_holding_portfolio": runs["duration_s"].median() * 10 / 2}
    pd.DataFrame([impact]).round(3).to_csv(RESULTS_DIR / "impact.csv", index=False)
    print(impact)


if __name__ == "__main__":
    main()
```

- [ ] **Step 6: Run scoring once the run set is complete**

Run: `cd backend && uv run --group eval python ../eval/score_backtest.py`
Expected: a metrics table is printed and all CSVs and PNGs are written. Sanity checks:
- "Always Bullish" coverage is 1.0
- agent coverage is below 1.0 if it gave Neutral stances
- n_calls is at most 80

- [ ] **Step 7: Commit**

```bash
cd /Users/peter/repos/investment-research-agent
git add eval/tickers.csv eval/run_backtest.py eval/leakage_probe.py eval/score_backtest.py eval/results
git commit -m "eval: layer 3 backtest run set, leakage probe and scoring vs baselines"
```

---

### Task 17: Evaluation Layer 1: faithfulness, human labels, plain-LLM baseline

**Files:**
- Create: `eval/run_faithfulness.py`
- Output: `eval/labels/claims_to_label_{A,B,C}.csv`, `eval/labels/claims_key.csv`, `eval/labels/baseline_claims.csv`, `eval/results/faithfulness_per_memo.csv`, `eval/results/faithfulness_metrics.json`, `eval/results/faithfulness_vs_baseline.png`

**Interfaces:**
- Consumes: `runs.jsonl` from Task 16, `store.get_memo`, `ParleyLLM`, `strategies.get_strategy`.
- CLI subcommands: `summary`, `make-labels`, `baseline`, `analyze`.

- [ ] **Step 1: Create `eval/run_faithfulness.py`**

```python
"""Layer 1: faithfulness.

    uv run --group eval python ../eval/run_faithfulness.py summary       # verifier scores per memo
    uv run --group eval python ../eval/run_faithfulness.py make-labels   # 100 claims -> 3 labeling sheets (blind)
    uv run --group eval python ../eval/run_faithfulness.py baseline      # plain LLM, no tools, same questions
    uv run --group eval python ../eval/run_faithfulness.py analyze       # after humans fill the sheets
"""
import argparse
import json
import random
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import AS_OF_DATES, LABELS_DIR, RESULTS_DIR, RUNS_PATH, load_tickers, read_jsonl  # noqa: E402

from app import store  # noqa: E402

LABELERS = ["A", "B", "C"]
N_CLAIMS, SEED = 100, 7


def _records() -> list[dict]:
    rows = [r for r in read_jsonl(RUNS_PATH) if not r.get("error") and r.get("memo_id")]
    return [rec for r in rows if (rec := store.get_memo(r["memo_id"]))]


def summary():
    recs = _records()
    df = pd.DataFrame([{"memo_id": r["id"], "ticker": r["ticker"], "as_of": r["as_of"], "claims": len(r["verification"]["verdicts"]),
                        "faithfulness": r["faithfulness"], "unsupported_rate": r["verification"]["unsupported_rate"],
                        "low_reliability": r["low_reliability"]} for r in recs])
    df.to_csv(RESULTS_DIR / "faithfulness_per_memo.csv", index=False)
    print(df.describe())
    print("Low-reliability memos:", int(df["low_reliability"].sum()), "of", len(df))


def make_labels():
    claims = []
    for r in _records():
        ev = {e["id"]: e for e in r["evidence"]}
        for v in r["verification"]["verdicts"]:
            cited = "\n---\n".join(f"[{i}] {ev[i]['content'][:1500]}" for i in v["evidence_ids"] if i in ev)
            claims.append({"memo_id": r["id"], "ticker": r["ticker"], "as_of": r["as_of"], "claim": v["text"],
                           "evidence": cited or "(no evidence cited)", "verifier": v["verdict"]})
    random.Random(SEED).shuffle(claims)
    sample = claims[:N_CLAIMS]
    for i, c in enumerate(sample):
        c["claim_id"] = i
    pd.DataFrame([{"claim_id": c["claim_id"], "verifier": c["verifier"]} for c in sample]).to_csv(
        LABELS_DIR / "claims_key.csv", index=False)
    for k, who in enumerate(LABELERS):
        part = [c for c in sample if c["claim_id"] % len(LABELERS) == k]
        pd.DataFrame([{"claim_id": c["claim_id"], "ticker": c["ticker"], "as_of": c["as_of"], "claim": c["claim"],
                       "evidence": c["evidence"], "human_label": "", "notes": ""} for c in part]).to_csv(
            LABELS_DIR / f"claims_to_label_{who}.csv", index=False)
    print(f"Wrote {len(sample)} claims to {len(LABELERS)} sheets. human_label must be supported / partially / unsupported.")


class BaselineNote(BaseModel):
    claims: list[str]
    stance: str


def baseline():
    from app.config import get_settings
    from app.llm import ParleyLLM, Trace
    from app.strategies import get_strategy

    llm, model = ParleyLLM(), get_settings().strong_model
    strategy, as_of = get_strategy("value"), AS_OF_DATES[-1]
    rows = []
    for t in load_tickers():
        note = llm.structured(
            step="baseline", model=model, trace=Trace(), system="You are a helpful assistant.",
            user=(f"I'm an individual investor following a {strategy['name']} strategy. As of {as_of}, give me a research "
                  f"note on {t['ticker']} with specific recent facts and figures (revenue, growth, margins, valuation, "
                  f"recent news) and whether it fits my strategy. Put each factual statement in `claims` (up to 12) "
                  f"and your overall view (Bullish/Neutral/Bearish) in `stance`."),
            schema=BaselineNote)
        rows += [{"ticker": t["ticker"], "as_of": as_of, "claim": c, "status": "", "notes": ""} for c in note.claims]
    pd.DataFrame(rows).to_csv(LABELS_DIR / "baseline_claims.csv", index=False)
    print(f"Wrote {len(rows)} baseline claims. Fill `status` with correct / wrong / stale / unverifiable, checking "
          f"each against SEC filings and news available on {as_of}.")


def analyze():
    from sklearn.metrics import cohen_kappa_score

    key = pd.read_csv(LABELS_DIR / "claims_key.csv")
    labels = pd.concat([pd.read_csv(LABELS_DIR / f"claims_to_label_{w}.csv") for w in LABELERS])
    labels["human_label"] = labels["human_label"].astype(str).str.strip().str.lower()
    df = labels.merge(key, on="claim_id")
    df = df[df["human_label"].isin(["supported", "partially", "unsupported"])]
    agree = float((df["human_label"] == df["verifier"]).mean())
    kappa = float(cohen_kappa_score(df["human_label"], df["verifier"]))
    binary_agree = float(((df["human_label"] == "supported") == (df["verifier"] == "supported")).mean())
    ours_bad = float((df["human_label"] == "unsupported").mean())

    base = pd.read_csv(LABELS_DIR / "baseline_claims.csv")
    base["status"] = base["status"].astype(str).str.strip().str.lower()
    checkable = base[base["status"].isin(["correct", "wrong", "stale"])]
    base_bad = float(checkable["status"].isin(["wrong", "stale"]).mean()) if len(checkable) else float("nan")

    out = {"human_labeled_claims": len(df), "verifier_human_agreement": round(agree, 3),
           "verifier_human_kappa": round(kappa, 3), "binary_agreement_supported_vs_not": round(binary_agree, 3),
           "ours_unsupported_rate_human": round(ours_bad, 3),
           "baseline_checkable_claims": len(checkable), "baseline_wrong_or_stale_rate": round(base_bad, 3),
           "baseline_unverifiable_claims": int((base["status"] == "unverifiable").sum())}
    (RESULTS_DIR / "faithfulness_metrics.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))

    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar(["Our memos\n(unsupported, human-checked)", "Plain LLM\n(wrong or stale)"], [ours_bad, base_bad],
           color=["#2563eb", "#9ca3af"])
    ax.set_ylim(0, 1); ax.set_ylabel("share of claims"); ax.set_title("Claim error rate")
    fig.tight_layout(); fig.savefig(RESULTS_DIR / "faithfulness_vs_baseline.png", dpi=150)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["summary", "make-labels", "baseline", "analyze"])
    {"summary": summary, "make-labels": make_labels, "baseline": baseline, "analyze": analyze}[p.parse_args().cmd]()
```

- [ ] **Step 2: Generate summary, labeling sheets and baseline**

```bash
cd backend
uv run --group eval python ../eval/run_faithfulness.py summary
uv run --group eval python ../eval/run_faithfulness.py make-labels
uv run --group eval python ../eval/run_faithfulness.py baseline
```

Expected:
- a per-memo summary
- three sheets of about 33 claims each
- `baseline_claims.csv` with up to 240 claims

- [ ] **Step 3: Human labeling session (team, ~1–2 h each)**

Each teammate opens their `claims_to_label_X.csv` and fills `human_label` with `supported`, `partially` or `unsupported`, judging only from the `evidence` column. The verifier's verdict is hidden on purpose. Together, the team fills `status` in `baseline_claims.csv`:
- `correct`, `wrong` or `stale`, checked against SEC filings and news available on the as-of date
- `unverifiable` if a claim can't be checked

- [ ] **Step 4: Analyze**

Run: `uv run --group eval python ../eval/run_faithfulness.py analyze`
Expected: JSON with agreement, kappa, our human-checked unsupported rate vs the baseline wrong-or-stale rate, plus a chart.

- [ ] **Step 5: Commit**

```bash
cd /Users/peter/repos/investment-research-agent
git add eval/run_faithfulness.py eval/labels eval/results
git commit -m "eval: layer 1 faithfulness, human-labeled verifier agreement and plain-LLM baseline"
```

---

### Task 18: README, demo checklist and final verification

**Files:**
- Create: `README.md`, `docs/demo-checklist.md`

- [ ] **Step 1: Write `README.md`**

Fill the bracketed result values from `eval/results/*` (they are the only blanks; everything else is final text):

````markdown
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

Requirements: Python 3.13 + [uv](https://docs.astral.sh/uv/), Node 20+.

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

## Evaluation (`eval/`, run from `backend/` with `uv run --group eval python ../eval/<script>.py`)

| Layer | Question | Result |
|---|---|---|
| Faithfulness | Are memo claims supported by their sources? | Verifier: [mean]% supported over [n] memos · verifier–human agreement [x]% (κ=[k]) on [n] claims · human-checked unsupported [y]% vs plain-LLM wrong/stale [z]% |
| Sentiment | Is news sentiment scored accurately? | Financial PhraseBank (n=500): ours macro-F1 [a] vs FinBERT [b], VADER [c], Loughran-McDonald [d] |
| Backtest | Do stances line up with later returns? | 3-month hit rate vs SPY [h]% (95% CI [lo]–[hi]) vs always-bullish [ab]%, momentum [m]%, sentiment-only [s]%; [k] runs flagged by the leakage probe |
| Impact | Time and cost per memo | median [t]s, ~$[c] at list price |

Scripts: `run_sentiment.py`, `run_backtest.py` (resumable), `leakage_probe.py`, `score_backtest.py`, `run_faithfulness.py {summary|make-labels|baseline|analyze}`.

## Limitations

- Small backtest sample (20 tickers × 4 dates), so results are directional only.
- Possible residual model-memory leakage: see `eval/results/leakage_probe.csv`.
- The LLM verifier can be wrong; its agreement with human labels is reported above.
- Free news coverage is thin for small caps.
- Annual-only fundamentals can be up to a year stale.
- Not investment advice.
````

- [ ] **Step 2: Write `docs/demo-checklist.md`**

```markdown
# Demo checklist (video + Demo Day)

Before recording:
- [ ] `uv run pytest -q` passes; backend and frontend running.
- [ ] Pre-run the demo memos so "Past memos" opens them instantly: AAPL (Value), NVDA (Momentum), KO (Dividend), plus one low-reliability example (look in eval results for one).
- [ ] Portfolio holds AAPL, MSFT, KO, NVDA, and a portfolio run was completed today.

Script (≤ 2 min):
1. Problem (15 s): pros have analysts and terminals; individuals have headlines and chatbots that make things up.
2. Live run (45 s): research MSFT under Growth. Narrate the trace: three analysts in parallel, the lead opens an 8-K, the verifier checks claims.
3. Memo (30 s): stance, % of claims verified, click a citation to show the source, strategy checklist.
4. Portfolio (15 s): table plus flagged holdings.
5. Does it work (15 s): one slide of eval numbers, including where it fails.

Failure fallbacks: if Parley is slow, open a cached memo from "Past memos" instead of running live.
```

- [ ] **Step 3: Final verification**

```bash
cd backend && uv run pytest -q
cd ../frontend && npm run build
cd .. && git status --short
```

Expected:
- all tests pass
- the frontend builds
- `git status` shows only the README and checklist as new, and **no `.env`**

Then run `git grep -n "sk-parley"`. It must return only the `REPLACE_ME` placeholder line in `backend/.env.example`.

- [ ] **Step 4: Commit**

```bash
git add README.md docs/demo-checklist.md
git commit -m "docs: README with architecture, setup, evaluation results and demo checklist"
```
