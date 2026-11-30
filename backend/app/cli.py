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
