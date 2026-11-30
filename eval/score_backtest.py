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
