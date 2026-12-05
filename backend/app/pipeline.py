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
                 save: bool = True, user_id: str | None = None, portfolio_run_id: str | None = None) -> Iterator[dict]:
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
        ver = verify(llm, memo, evidence, model=s.strong_model, trace=trace, threshold=s.low_reliability_threshold,
                     rules=strategy["rules"])
        warn = " — LOW RELIABILITY" if ver["low_reliability"] else ""
        yield _step("verifier", "done", f"{ver['faithfulness']:.0%} of claims supported{warn}")

        duration_s = round(time.monotonic() - t0, 1)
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
            "evidence": evidence.to_list(), "trace": trace.to_dict(), "gaps": g.gaps, "markets": g.markets,
            "disclaimer": DISCLAIMER, "duration_s": duration_s,
            "over_target": duration_s > s.target_run_s,
        }
        if save:
            store.save_memo(record, user_id, portfolio_run_id)
        yield {"type": "memo", "memo_id": record["id"], "record": record}
    except UnknownTicker as exc:
        yield {"type": "error", "message": str(exc)}
    except Exception as exc:
        yield {"type": "error", "message": f"{type(exc).__name__}: {exc}"}
