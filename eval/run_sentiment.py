"""Layer 2: sentiment accuracy on Financial PhraseBank (sentences_allagree).

Compares our LLM scorer (FAST_MODEL) with VADER, the Loughran-McDonald lexicon and FinBERT.
Thresholds below are fixed BEFORE looking at results.
"""
import io
import random
import sys
import time
import zipfile
from pathlib import Path

import httpx
import matplotlib.pyplot as plt
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA_DIR, RESULTS_DIR  # noqa: E402

PHRASEBANK_URL = "https://huggingface.co/datasets/takala/financial_phrasebank/resolve/main/data/FinancialPhraseBank-v1.0.zip"
LLM_THRESHOLD, VADER_THRESHOLD = 0.15, 0.05
N_SAMPLE, SEED = 500, 42
LABELS = ["positive", "negative", "neutral"]
FINBERT_NOTE = "ProsusAI/finbert was fine-tuned on Financial PhraseBank — score is optimistic (train/test overlap)."


def load_phrasebank() -> list[tuple[str, str]]:
    zpath = DATA_DIR / "FinancialPhraseBank-v1.0.zip"
    if not zpath.exists():
        resp = httpx.get(PHRASEBANK_URL, follow_redirects=True, timeout=60)
        resp.raise_for_status()
        zpath.write_bytes(resp.content)
    with zipfile.ZipFile(zpath) as z:
        name = next(n for n in z.namelist() if n.endswith("Sentences_AllAgree.txt"))
        lines = io.TextIOWrapper(z.open(name), encoding="latin-1").read().splitlines()
    rows = [tuple(line.rsplit("@", 1)) for line in lines if "@" in line]
    random.Random(SEED).shuffle(rows)
    return [(t.strip(), lab.strip()) for t, lab in rows[:N_SAMPLE]]


def to_label(score: float, threshold: float) -> str:
    return "positive" if score > threshold else "negative" if score < -threshold else "neutral"


def run_llm(texts):
    from app.agents.sentiment import score_texts
    from app.config import get_settings
    from app.llm import ParleyLLM, Trace

    trace, llm, model = Trace(), ParleyLLM(), get_settings().fast_model
    items = [(str(i), t) for i, t in enumerate(texts)]
    scores = {}
    for start in range(0, len(items), 25):
        try:
            scores.update(score_texts(llm, items[start:start + 25], model=model, trace=trace, subject=None,
                                      batch_size=25))
        except Exception as exc:  # a failed batch leaves its items missing; the run continues
            print(f"batch at {start} failed: {type(exc).__name__}: {exc}")
    # Items the model omitted (or whose batch failed) are predicted "missing", which counts as wrong.
    preds = [to_label(scores[str(i)].score, LLM_THRESHOLD) if str(i) in scores else "missing" for i in range(len(texts))]
    return preds, trace.totals()["cost_usd"]


def run_vader(texts):
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

    sia = SentimentIntensityAnalyzer()
    return [to_label(sia.polarity_scores(t)["compound"], VADER_THRESHOLD) for t in texts], 0.0


def run_lm(texts):
    import pysentiment2 as ps

    lm = ps.LM()
    return [to_label(lm.get_score(lm.tokenize(t))["Polarity"], 0.0) for t in texts], 0.0


def run_finbert(texts):
    from transformers import pipeline

    clf = pipeline("text-classification", model="ProsusAI/finbert", truncation=True)
    return [r["label"].lower() for r in clf(texts, batch_size=32)], 0.0


def main():
    data = load_phrasebank()
    texts, gold = [t for t, _ in data], [lab for _, lab in data]
    preds_df = pd.DataFrame({"text": texts, "gold": gold})
    metrics = []
    for name, fn in [("LLM (ours)", run_llm), ("VADER", run_vader), ("Loughran-McDonald", run_lm), ("FinBERT", run_finbert)]:
        t0 = time.monotonic()
        preds, cost = fn(texts)
        secs = time.monotonic() - t0
        preds_df[name] = preds
        metrics.append({"system": name, "n": len(texts), "n_missing": sum(p == "missing" for p in preds),
                        "accuracy": accuracy_score(gold, preds),
                        "macro_f1": f1_score(gold, preds, labels=LABELS, average="macro", zero_division=0),
                        "note": FINBERT_NOTE if name == "FinBERT" else "", "seconds": round(secs, 1),
                        "seconds_per_1k": round(secs / len(texts) * 1000, 1),
                        "cost_usd_per_1k_list_price": round(cost / len(texts) * 1000, 4)})
        print(metrics[-1])
    print("NOTE:", FINBERT_NOTE)
    preds_df.to_csv(RESULTS_DIR / "sentiment_predictions.csv", index=False)
    m = pd.DataFrame(metrics)
    m.to_csv(RESULTS_DIR / "sentiment_metrics.csv", index=False)
    ax = m.plot.bar(x="system", y=["accuracy", "macro_f1"], rot=0, ylim=(0, 1), figsize=(8, 4),
                    title=f"Sentiment on Financial PhraseBank (all-agree, n={N_SAMPLE})")
    ax.figure.tight_layout()
    ax.figure.savefig(RESULTS_DIR / "sentiment_accuracy.png", dpi=150)


if __name__ == "__main__":
    main()
