"""Does the model already know what happened after each as-of date? Ask it with NO data.

Resumable: rows are appended as they finish; (ticker, as_of) pairs already answered without error are skipped,
and failed pairs are retried on rerun (they stay in the file as a record, and scoring keeps the last row per pair).

    uv run --group eval python ../eval/leakage_probe.py
"""
import csv
import sys
from pathlib import Path

import pandas as pd
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import AS_OF_DATES, RESULTS_DIR, forward_returns, load_tickers  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.llm import ParleyLLM, Trace  # noqa: E402

LEAK_PATH = RESULTS_DIR / "leakage_probe.csv"
COLUMNS = ["ticker", "as_of", "knows", "estimate_pct", "actual_pct", "leak_flag", "reasoning", "error"]


class LeakageGuess(BaseModel):
    knows: bool
    estimated_return_pct: float | None = None
    reasoning: str


def answered_pairs() -> set[tuple[str, str]]:
    if not LEAK_PATH.exists() or LEAK_PATH.stat().st_size == 0:
        return set()
    df = pd.read_csv(LEAK_PATH, dtype={"as_of": str})
    ok = df[df["error"].isna()]
    return set(zip(ok["ticker"], ok["as_of"]))


def main():
    llm, model = ParleyLLM(), get_settings().strong_model
    done = answered_pairs()
    write_header = not LEAK_PATH.exists() or LEAK_PATH.stat().st_size == 0
    with open(LEAK_PATH, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if write_header:
            w.writeheader()
        for d in AS_OF_DATES:
            for t in load_tickers():
                ticker = t["ticker"]
                if (ticker, d) in done:
                    continue
                row = {"ticker": ticker, "as_of": d, "knows": None, "estimate_pct": None, "actual_pct": None,
                       "leak_flag": False, "reasoning": None, "error": None}
                try:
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
                    row.update(knows=g.knows, estimate_pct=g.estimated_return_pct,
                               actual_pct=None if actual is None else round(actual * 100, 2),
                               leak_flag=flagged, reasoning=g.reasoning)
                except Exception as e:  # record and continue; one bad call must not lose the other 79
                    row["error"] = f"{type(e).__name__}: {e}"
                w.writerow(row)
                f.flush()
                print(ticker, d, row["error"] or ("LEAK" if row["leak_flag"] else "ok"))


if __name__ == "__main__":
    main()
