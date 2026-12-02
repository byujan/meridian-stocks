import json
from datetime import date
from typing import Iterator

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import iterate_in_threadpool

from . import auth, store, strategies
from .auth import current_user
from .config import get_settings
from .chat import ChatRequest, chat_stream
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
    return _sse(run_research(ticker, req.strategy_id, as_of, llm=llm, user_id=user["id"]))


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
    return _sse(chat_stream(get_memo(memo_id, user), req.messages, llm))


@app.get("/api/sentiment/{memo_id}")
def get_sentiment(memo_id: str, user: User = Depends(current_user)):
    return get_memo(memo_id, user)["sentiment"]


@app.get("/api/prices/{ticker}")
def get_prices(ticker: str, as_of: date | None = None, user: User = Depends(current_user)):
    try:
        return prices.get_price_history(_check_ticker(ticker), (as_of or date.today()).isoformat())
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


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
    return _sse(run_portfolio(tickers, req.strategy_id, as_of, llm=llm, user_id=user["id"]))
