"""Layer 1: faithfulness.

    uv run --group eval python ../eval/run_faithfulness.py summary       # verifier scores per memo
    uv run --group eval python ../eval/run_faithfulness.py make-labels   # 100 claims -> 3 labeling sheets (blind)
    uv run --group eval python ../eval/run_faithfulness.py baseline      # plain LLM, no tools, same questions
    uv run --group eval python ../eval/run_faithfulness.py analyze       # after humans fill the sheets
"""
import argparse
import json
import math
import random
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import AS_OF_DATES, LABELS_DIR, RESULTS_DIR, RUNS_PATH, load_tickers, read_jsonl  # noqa: E402

from app import store  # noqa: E402

LABELERS = ["A", "B", "C"]
N_CLAIMS, SEED = 100, 7


def _records() -> list[dict]:
    rows = [r for r in read_jsonl(RUNS_PATH) if not r.get("error") and r.get("memo_id")]
    return [rec for r in rows if (rec := store.get_memo(r["memo_id"]))]


def _num(x) -> float | None:
    """Round a metric for JSON; NaN and missing values become None."""
    if x is None:
        return None
    f = float(x)
    return None if math.isnan(f) else round(f, 3)


def summary():
    recs = _records()
    if not recs:
        print("No memo records found.")
        return
    df = pd.DataFrame([{"memo_id": r["id"], "ticker": r["ticker"], "as_of": r["as_of"], "claims": len(r["verification"]["verdicts"]),
                        "faithfulness": r["faithfulness"], "unsupported_rate": r["verification"]["unsupported_rate"],
                        "low_reliability": r["low_reliability"]} for r in recs])
    df.to_csv(RESULTS_DIR / "faithfulness_per_memo.csv", index=False)
    print(df.describe())
    print("Low-reliability memos:", int(df["low_reliability"].sum()), "of", len(df))


def make_labels():
    claims = []
    for r in _records():
        ev = {e["id"]: e for e in r["evidence"]}
        for v in r["verification"]["verdicts"]:
            cited = "\n---\n".join(f"[{i}] {ev[i]['content'][:1500]}" for i in v["evidence_ids"] if i in ev)
            claims.append({"memo_id": r["id"], "ticker": r["ticker"], "as_of": r["as_of"], "claim": v["text"],
                           "evidence": cited or "(no evidence cited)", "verifier": v["verdict"]})
    random.Random(SEED).shuffle(claims)
    sample = claims[:N_CLAIMS]
    for i, c in enumerate(sample):
        c["claim_id"] = i
    pd.DataFrame([{"claim_id": c["claim_id"], "verifier": c["verifier"]} for c in sample]).to_csv(
        LABELS_DIR / "claims_key.csv", index=False)
    for k, who in enumerate(LABELERS):
        part = [c for c in sample if c["claim_id"] % len(LABELERS) == k]
        pd.DataFrame([{"claim_id": c["claim_id"], "ticker": c["ticker"], "as_of": c["as_of"], "claim": c["claim"],
                       "evidence": c["evidence"], "human_label": "", "notes": ""} for c in part]).to_csv(
            LABELS_DIR / f"claims_to_label_{who}.csv", index=False)
    print(f"Wrote {len(sample)} claims to {len(LABELERS)} sheets. human_label must be supported / partially / unsupported.")


class BaselineNote(BaseModel):
    claims: list[str]
    stance: str


def baseline():
    from app.config import get_settings
    from app.llm import ParleyLLM, Trace
    from app.strategies import get_strategy

    llm, model = ParleyLLM(), get_settings().strong_model
    strategy, as_of = get_strategy("value"), AS_OF_DATES[-1]
    rows = []
    for t in load_tickers():
        try:
            note = llm.structured(
                step="baseline", model=model, trace=Trace(), system="You are a helpful assistant.",
                user=(f"I'm an individual investor following a {strategy['name']} strategy. As of {as_of}, give me a research "
                      f"note on {t['ticker']} with specific recent facts and figures (revenue, growth, margins, valuation, "
                      f"recent news) and whether it fits my strategy. Put each factual statement in `claims` (up to 12) "
                      f"and your overall view (Bullish/Neutral/Bearish) in `stance`."),
                schema=BaselineNote)
        except Exception as e:  # one failing ticker should not lose the rest of the baseline
            print(f"Skipped {t['ticker']}: {type(e).__name__}: {e}")
            continue
        rows += [{"ticker": t["ticker"], "as_of": as_of, "claim": c, "status": "", "notes": ""} for c in note.claims]
    pd.DataFrame(rows).to_csv(LABELS_DIR / "baseline_claims.csv", index=False)
    print(f"Wrote {len(rows)} baseline claims. Fill `status` with correct / wrong / stale / unverifiable, checking "
          f"each against SEC filings and news available on {as_of}.")


def analyze():
    from sklearn.metrics import cohen_kappa_score

    key = pd.read_csv(LABELS_DIR / "claims_key.csv")
    labels = pd.concat([pd.read_csv(LABELS_DIR / f"claims_to_label_{w}.csv") for w in LABELERS])
    labels["human_label"] = labels["human_label"].astype(str).str.strip().str.lower()
    df = labels.merge(key, on="claim_id")
    df = df[df["human_label"].isin(["supported", "partially", "unsupported"])]
    if df.empty:
        raise SystemExit("No human labels found — fill human_label in eval/labels/claims_to_label_*.csv first.")
    if len(df) < N_CLAIMS:
        print(f"WARNING: only {len(df)} of {N_CLAIMS} claims have human labels.")

    agree = float((df["human_label"] == df["verifier"]).mean())
    seen = set(df["human_label"]) | set(df["verifier"])
    kappa = float(cohen_kappa_score(df["human_label"], df["verifier"])) if len(seen) >= 2 else None
    binary_agree = float(((df["human_label"] == "supported") == (df["verifier"] == "supported")).mean())
    ours_bad = float((df["human_label"] == "unsupported").mean())
    ours_bad_or_partial = float(df["human_label"].isin(["unsupported", "partially"]).mean())

    base = pd.read_csv(LABELS_DIR / "baseline_claims.csv")
    base["status"] = base["status"].astype(str).str.strip().str.lower()
    checkable = base[base["status"].isin(["correct", "wrong", "stale"])]
    labeled = base[base["status"].isin(["correct", "wrong", "stale", "unverifiable"])]
    base_bad = float(checkable["status"].isin(["wrong", "stale"]).mean()) if len(checkable) else None
    base_bad_or_unver = float(labeled["status"].isin(["wrong", "stale", "unverifiable"]).mean()) if len(labeled) else None

    out = {"human_labeled_claims": len(df), "verifier_human_agreement": _num(agree),
           "verifier_human_kappa": _num(kappa), "binary_agreement_supported_vs_not": _num(binary_agree),
           "ours_unsupported_rate_human": _num(ours_bad),
           "ours_unsupported_or_partial_rate_human": _num(ours_bad_or_partial),
           "baseline_checkable_claims": len(checkable), "baseline_wrong_or_stale_rate": _num(base_bad),
           "baseline_labeled_claims": len(labeled),
           "baseline_wrong_stale_or_unverifiable_rate": _num(base_bad_or_unver),
           "baseline_unverifiable_claims": int((base["status"] == "unverifiable").sum())}
    (RESULTS_DIR / "faithfulness_metrics.json").write_text(json.dumps(out, indent=2, allow_nan=False))
    print(json.dumps(out, indent=2, allow_nan=False))

    nan = float("nan")
    values = [ours_bad, ours_bad_or_partial, base_bad if base_bad is not None else nan,
              base_bad_or_unver if base_bad_or_unver is not None else nan]
    names = ["Ours:\nunsupported", "Ours:\nunsupported or partial", "Baseline:\nwrong or stale\n(checkable only)",
             "Baseline:\nwrong, stale or\nunverifiable"]
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.bar(names, values, color=["#2563eb", "#60a5fa", "#9ca3af", "#6b7280"])
    ax.set_ylim(0, 1); ax.set_ylabel("share of claims")
    ax.set_title("Claim error rate (ours: vs cited sources; baseline: vs ground truth)", fontsize=10)
    fig.tight_layout(); fig.savefig(RESULTS_DIR / "faithfulness_vs_baseline.png", dpi=150)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["summary", "make-labels", "baseline", "analyze"])
    {"summary": summary, "make-labels": make_labels, "baseline": baseline, "analyze": analyze}[p.parse_args().cmd]()
