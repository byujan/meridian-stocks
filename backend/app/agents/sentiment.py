from collections import defaultdict
from statistics import mean

from ..evidence import Evidence
from ..llm import LLM, Trace
from .schemas import SentimentBatch, SentimentItem

SYSTEM = """You rate financial news sentiment for a company's shareholders.
For each item return:
- score: -1 (clearly negative for the stock) to +1 (clearly positive); 0 = neutral or mixed.
- relevance: 0 (not about this company) to 1 (directly and mainly about this company).
- reason: at most 15 words.
Return exactly one entry per input item, reusing the item's id exactly."""


def score_texts(llm: LLM, items: list[tuple[str, str]], *, model: str, trace: Trace,
                subject: str | None = None, batch_size: int = 20) -> dict[str, SentimentItem]:
    about = (f"The company is {subject}." if subject
             else "These are standalone financial sentences; rate each one's sentiment and set relevance to 1.")
    out: dict[str, SentimentItem] = {}
    for i in range(0, len(items), batch_size):
        batch = dict(items[i:i + batch_size])
        listing = "\n".join(f"[{iid}] {text}" for iid, text in batch.items())
        res = llm.structured(step="sentiment", model=model, system=SYSTEM,
                             user=f"{about}\n\nItems:\n{listing}", schema=SentimentBatch, trace=trace)
        for item in res.items:
            if item.id in batch:
                out[item.id] = item
    return out


def sentiment_trend(news: list[Evidence], scores: dict[str, SentimentItem]) -> list[dict]:
    by_day: dict[str, list[float]] = defaultdict(list)
    for ev in news:
        s = scores.get(ev.id)
        if s and ev.date and s.relevance >= 0.3:
            by_day[ev.date].append(s.score)
    return [{"date": d, "score": round(mean(v), 3), "n": len(v)} for d, v in sorted(by_day.items())]


def weighted_mean(scores: dict[str, SentimentItem]) -> float | None:
    weight = sum(s.relevance for s in scores.values())
    if weight <= 0:
        return None
    return round(sum(s.score * s.relevance for s in scores.values()) / weight, 3)
