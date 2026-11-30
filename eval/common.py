"""Shared helpers for evaluation scripts. Run scripts from backend/:
    uv run --group eval python ../eval/<script>.py
"""
import csv
import json
from datetime import date, timedelta
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
DATA_DIR, RESULTS_DIR, LABELS_DIR = EVAL_DIR / "data", EVAL_DIR / "results", EVAL_DIR / "labels"
for d in (DATA_DIR, RESULTS_DIR, LABELS_DIR):
    d.mkdir(exist_ok=True)
RUNS_PATH = RESULTS_DIR / "runs.jsonl"

# As recent as possible while leaving a full 3-month (63 trading day) window before today (2026-11-30).
AS_OF_DATES = ["2026-05-15", "2026-06-15", "2026-07-15", "2026-08-14"]


def load_tickers() -> list[dict]:
    with open(EVAL_DIR / "tickers.csv") as f:
        return list(csv.DictReader(f))


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def append_jsonl(path: Path, obj: dict) -> None:
    with open(path, "a") as f:
        f.write(json.dumps(obj) + "\n")


def forward_returns(ticker: str, as_of: str) -> dict:
    """Eval-only: looks AFTER as_of on purpose, to score predictions. Never import this into app code."""
    from app.data.prices import _download

    start = date.fromisoformat(as_of) - timedelta(days=320)
    rows = _download(ticker, start, date.fromisoformat(as_of) + timedelta(days=110))
    idx = max((i for i, r in enumerate(rows) if r["date"] <= as_of), default=None)
    if idx is None:
        return {"ret_1m": None, "ret_3m": None, "above_200dma": None}

    def fwd(n: int):
        return rows[idx + n]["close"] / rows[idx]["close"] - 1 if idx + n < len(rows) else None

    closes = [r["close"] for r in rows[: idx + 1]]
    above = closes[-1] > sum(closes[-200:]) / 200 if len(closes) >= 200 else None
    return {"ret_1m": fwd(21), "ret_3m": fwd(63), "above_200dma": above}
