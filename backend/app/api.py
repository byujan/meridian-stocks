import json
from datetime import date
from typing import Iterator

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import iterate_in_threadpool

from . import auth, jobs, store, strategies
from .auth import current_user
from .config import get_settings
from .chat import ChatRequest, chat_stream
from .financials import analysis_stream, financial_sources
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


def _sse(events: Iterator[dict | None], headers: dict | None = None) -> StreamingResponse:
    async def stream():
        async for ev in iterate_in_threadpool(events):
            yield ": ping\n\n" if ev is None else f"data: {json.dumps(ev)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", **(headers or {})})


def _follow(run: jobs.Run, after: int = 0) -> StreamingResponse:
    """Stream a background run. Closing the stream leaves the run going; reattach with /api/runs/{id}/events."""
    return _sse(jobs.follow(run, after), {"X-Run-Id": run.id})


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


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=256)


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


User = dict


@app.get("/api/health")
def health():
    return {"ok": True}


# --- auth -------------------------------------------------------------------
@app.get("/api/auth/status")
def auth_status():
    has_users = store.count_users() > 0
    return {"has_users": has_users, "signup_allowed": get_settings().allow_signup or not has_users}


@app.post("/api/auth/register")
def register(body: Credentials, response: Response):
    if store.count_users() > 0 and not get_settings().allow_signup:
        raise HTTPException(403, "New accounts are turned off on this server.")
    if store.get_user_by_name(body.username):
        raise HTTPException(409, "That username is taken.")
    user = store.create_user(body.username, auth.hash_password(body.password))
    auth.start_session(response, user["id"])
    return user


@app.post("/api/auth/login")
def login(body: LoginBody, response: Response):
    user = auth.authenticate(body.username, body.password)
    auth.start_session(response, user["id"])
    return user


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    auth.end_session(request, response)
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: User = Depends(current_user)):
    return user


# --- app (every route below requires a signed-in user) ----------------------


@app.get("/api/strategies")
def list_strategies(user: User = Depends(current_user)):
    return strategies.list_strategies()


@app.put("/api/strategies/{sid}")
def update_strategy(sid: str, body: StrategyUpdate, user: User = Depends(current_user)):
    s = strategies.update_strategy(sid, body.rules, body.description)
    if s is None:
        raise HTTPException(404, "Unknown strategy")
    return s


@app.post("/api/research")
def research(req: ResearchRequest, user: User = Depends(current_user), llm: LLM = Depends(get_llm)):
    as_of = _check_run_args(req.strategy_id, req.as_of)
    ticker = _check_ticker(req.ticker)
    params = {"ticker": ticker, "strategy_id": req.strategy_id, "as_of": as_of}
    run = jobs.start(user["id"], "research", params,
                     run_research(ticker, req.strategy_id, as_of, llm=llm, user_id=user["id"]))
    return _follow(run)


@app.get("/api/memos")
def list_memos(user: User = Depends(current_user)):
    return store.list_memos(user["id"])


@app.get("/api/memos/{memo_id}")
def get_memo(memo_id: str, user: User = Depends(current_user)):
    rec = store.get_memo(memo_id, user["id"])
    if rec is None:
        raise HTTPException(404, "Memo not found")
    return rec


@app.post("/api/memos/{memo_id}/chat")
def memo_chat(memo_id: str, req: ChatRequest, user: User = Depends(current_user), llm: LLM = Depends(get_llm)):
    rec = get_memo(memo_id, user)
    review = store.get_portfolio_run(rec["portfolio_run_id"], user["id"]) if rec.get("portfolio_run_id") else None
    return _sse(chat_stream(rec, req.messages, llm, _sources_or_none(rec), review))


def _sources_or_none(rec: dict) -> list[dict]:
    try:
        return financial_sources(rec)
    except Exception:  # SEC unreachable: the chat still works from the memo itself
        return []


@app.get("/api/memos/{memo_id}/financials")
def memo_financials(memo_id: str, user: User = Depends(current_user)):
    """The Financials tab: SEC figures and filings as of the memo date, plus the same figures as citable sources."""
    rec = get_memo(memo_id, user)
    try:
        return {"fundamentals": edgar.get_fundamentals(rec["ticker"], rec["as_of"]),
                "filings": edgar.list_filings(rec["ticker"], rec["as_of"], forms=("10-K", "10-Q", "8-K"), limit=12),
                "sources": financial_sources(rec)}
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"SEC data unavailable: {exc}") from exc


@app.post("/api/memos/{memo_id}/financials/analysis")
def memo_financial_analysis(memo_id: str, user: User = Depends(current_user), llm: LLM = Depends(get_llm)):
    """Write (or rewrite) the AI analysis of the financials. It runs as a background job, so it is finished
    and saved even if the page is left; a request while one is running joins it."""
    rec = get_memo(memo_id, user)
    running = next((r for r in jobs.list_for(user["id"])
                    if r.kind == "analysis" and r.params.get("memo_id") == memo_id and r.status == "running"), None)
    if running:
        return _follow(running)
    run = jobs.start(user["id"], "analysis", {"memo_id": memo_id, "ticker": rec["ticker"]},
                     analysis_stream(rec, llm, _sources_or_none(rec)))
    return _follow(run)


@app.get("/api/sentiment/{memo_id}")
def get_sentiment(memo_id: str, user: User = Depends(current_user)):
    return get_memo(memo_id, user)["sentiment"]


@app.get("/api/prices/{ticker}")
def get_prices(ticker: str, as_of: date | None = None, user: User = Depends(current_user)):
    try:
        return prices.get_price_history(_check_ticker(ticker), (as_of or date.today()).isoformat())
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/fundamentals/{ticker}")
def get_fundamentals(ticker: str, as_of: date | None = None, user: User = Depends(current_user)):
    """SEC figures and recent filings as they stood on as_of (a memo's date), for the memo's Financials tab."""
    t, day = _check_ticker(ticker), (as_of or date.today()).isoformat()
    try:
        return {"fundamentals": edgar.get_fundamentals(t, day),
                "filings": edgar.list_filings(t, day, forms=("10-K", "10-Q", "8-K"), limit=12)}
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"SEC data unavailable: {exc}") from exc


@app.get("/api/portfolio")
def get_portfolio(user: User = Depends(current_user)):
    return {"holdings": store.get_holdings(user["id"])}


@app.put("/api/portfolio")
def put_portfolio(body: PortfolioBody, user: User = Depends(current_user)):
    unknown = []
    for h in body.holdings:
        try:
            edgar.resolve_ticker(h.ticker)
        except edgar.UnknownTicker:
            unknown.append(h.ticker)
    if unknown:
        raise HTTPException(400, f"Unknown tickers: {', '.join(unknown)}")
    store.set_holdings(user["id"], [h.model_dump() for h in body.holdings])
    return get_portfolio(user)


@app.post("/api/portfolio/run")
def portfolio_run(req: PortfolioRunRequest, user: User = Depends(current_user), llm: LLM = Depends(get_llm)):
    as_of = _check_run_args(req.strategy_id, req.as_of)
    tickers = [h["ticker"] for h in store.get_holdings(user["id"])]
    if not tickers:
        raise HTTPException(400, "Portfolio is empty. Add holdings first.")
    if jobs.active(user["id"], "portfolio"):
        raise HTTPException(409, "A portfolio run is already in progress.")
    params = {"tickers": tickers, "strategy_id": req.strategy_id, "as_of": as_of}
    run_id = jobs.new_id()  # the memos it writes are tagged with this id, so they stay grouped as one review
    run = jobs.start(user["id"], "portfolio", params,
                     run_portfolio(tickers, req.strategy_id, as_of, llm=llm, user_id=user["id"], run_id=run_id),
                     on_finish=lambda r: store.save_portfolio_run(r.id, r.user_id, _portfolio_result(r)), run_id=run_id)
    return _follow(run)


def _portfolio_result(run: jobs.Run) -> dict:
    rows = {e["ticker"]: e for e in run.events if e.get("type") == "portfolio_row"}
    summary = next((e for e in reversed(run.events) if e.get("type") == "portfolio_summary"), None)
    return {"run_id": run.id, **run.params, "created_at": run.created_at,
            "rows": [rows[t] for t in run.params["tickers"] if t in rows], "summary": summary}


@app.get("/api/portfolio/last")
def last_portfolio(user: User = Depends(current_user)):
    """The most recent finished portfolio run, so results survive leaving the page."""
    return store.last_portfolio_run(user["id"])


@app.get("/api/portfolio/runs")
def portfolio_runs(user: User = Depends(current_user)):
    return store.list_portfolio_runs(user["id"])


@app.get("/api/portfolio/runs/{run_id}")
def portfolio_run_result(run_id: str, user: User = Depends(current_user)):
    res = store.get_portfolio_run(run_id, user["id"])
    if res is None:
        raise HTTPException(404, "Portfolio review not found")
    return res


# --- background runs --------------------------------------------------------
@app.get("/api/runs")
def list_runs(user: User = Depends(current_user)):
    return [r.summary() for r in jobs.list_for(user["id"])]


@app.get("/api/runs/{run_id}/events")
def run_events(run_id: str, after: int = 0, user: User = Depends(current_user)):
    run = jobs.get(run_id, user["id"])
    if run is None:
        raise HTTPException(404, "Run not found. It may have finished over an hour ago or the backend restarted.")
    return _follow(run, after)
