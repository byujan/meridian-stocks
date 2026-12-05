import queue
from concurrent.futures import ThreadPoolExecutor
from typing import Iterator

from .agents.schemas import PortfolioSummary
from .config import get_settings
from .llm import LLM, Trace
from .pipeline import run_research

_DONE = object()


def run_portfolio(tickers: list[str], strategy_id: str, as_of: str | None = None, *, llm: LLM,
                  user_id: str | None = None, run_id: str | None = None) -> Iterator[dict]:
    if not tickers:
        yield {"type": "error", "message": "Portfolio is empty. Add holdings first."}
        return

    events: queue.Queue = queue.Queue()

    def worker(ticker: str) -> None:
        try:
            for ev in run_research(ticker, strategy_id, as_of, llm=llm, user_id=user_id, portfolio_run_id=run_id):
                events.put({**ev, "ticker": ticker})
        except Exception as exc:
            events.put({"type": "error", "message": f"{type(exc).__name__}: {exc}", "ticker": ticker})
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
    try:
        summary = llm.structured(
            step="portfolio_summary", model=s.fast_model,
            system="Summarize research results for an individual investor's portfolio in 3-5 sentences. Flag holdings "
                   "that are Bearish, low-confidence or low-reliability, with a one-line reason each. Research only, "
                   "never advice to buy or sell.",
            user=f"Strategy: {strategy_id}\nHoldings:\n{listing}", schema=PortfolioSummary, trace=Trace())
    except Exception as exc:
        yield {"type": "portfolio_summary", "summary": f"Summary unavailable ({type(exc).__name__}).", "flagged": []}
        return
    yield {"type": "portfolio_summary", **summary.model_dump()}
