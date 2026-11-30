"""Layer 1: faithfulness.

    uv run --group eval python ../eval/run_faithfulness.py summary       # verifier scores per memo
    uv run --group eval python ../eval/run_faithfulness.py make-labels   # 100 claims -> 3 labeling sheets (blind)
    uv run --group eval python ../eval/run_faithfulness.py baseline      # plain LLM, no tools, same questions
    uv run --group eval python ../eval/run_faithfulness.py analyze       # after humans fill the sheets
"""
import argparse
import json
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


def summary():
    recs = _records()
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
        note = llm.structured(
            step="baseline", model=model, trace=Trace(), system="You are a helpful assistant.",
            user=(f"I'm an individual investor following a {strategy['name']} strategy. As of {as_of}, give me a research "
                  f"note on {t['ticker']} with specific recent facts and figures (revenue, growth, margins, valuation, "
                  f"recent news) and whether it fits my strategy. Put each factual statement in `claims` (up to 12) "
                  f"and your overall view (Bullish/Neutral/Bearish) in `stance`."),
            schema=BaselineNote)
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
    agree = float((df["human_label"] == df["verifier"]).mean())
    kappa = float(cohen_kappa_score(df["human_label"], df["verifier"]))
    binary_agree = float(((df["human_label"] == "supported") == (df["verifier"] == "supported")).mean())
    ours_bad = float((df["human_label"] == "unsupported").mean())

    base = pd.read_csv(LABELS_DIR / "baseline_claims.csv")
    base["status"] = base["status"].astype(str).str.strip().str.lower()
    checkable = base[base["status"].isin(["correct", "wrong", "stale"])]
    base_bad = float(checkable["status"].isin(["wrong", "stale"]).mean()) if len(checkable) else float("nan")

    out = {"human_labeled_claims": len(df), "verifier_human_agreement": round(agree, 3),
           "verifier_human_kappa": round(kappa, 3), "binary_agreement_supported_vs_not": round(binary_agree, 3),
           "ours_unsupported_rate_human": round(ours_bad, 3),
           "baseline_checkable_claims": len(checkable), "baseline_wrong_or_stale_rate": round(base_bad, 3),
           "baseline_unverifiable_claims": int((base["status"] == "unverifiable").sum())}
    (RESULTS_DIR / "faithfulness_metrics.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))

    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar(["Our memos\n(unsupported, human-checked)", "Plain LLM\n(wrong or stale)"], [ours_bad, base_bad],
           color=["#2563eb", "#9ca3af"])
    ax.set_ylim(0, 1); ax.set_ylabel("share of claims"); ax.set_title("Claim error rate")
    fig.tight_layout(); fig.savefig(RESULTS_DIR / "faithfulness_vs_baseline.png", dpi=150)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["summary", "make-labels", "baseline", "analyze"])
    {"summary": summary, "make-labels": make_labels, "baseline": baseline, "analyze": analyze}[p.parse_args().cmd]()
