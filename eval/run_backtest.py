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
        try:
            for ev in run_research(ticker, a.strategy, as_of, llm=llm):
                if ev["type"] == "memo":
                    r = ev["record"]
                    row.update(memo_id=ev["memo_id"], stance=r["stance"], confidence=r["confidence"],
                               faithfulness=r["faithfulness"], low_reliability=r["low_reliability"],
                               sentiment_mean=r["sentiment"]["mean"], cost_usd=r["trace"]["totals"]["cost_usd"],
                               duration_s=r["duration_s"])
                elif ev["type"] == "error":
                    row["error"] = ev["message"]
        except Exception as e:  # keep the run going; the failure is recorded as a row
            row["error"] = f"{type(e).__name__}: {e}"
        append_jsonl(RUNS_PATH, row)
        print(f"[{n}/{len(todo)}] {ticker} {as_of}: {row.get('stance') or row['error']}")


if __name__ == "__main__":
    main()
