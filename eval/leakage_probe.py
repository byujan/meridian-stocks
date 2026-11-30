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
