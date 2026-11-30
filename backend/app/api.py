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
    try:
        return prices.get_price_history(_check_ticker(ticker), (as_of or date.today()).isoformat())
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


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
