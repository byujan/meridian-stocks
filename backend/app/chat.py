"""Chat about one saved memo, grounded in that memo's own sources.

A memo's evidence is small (a few thousand tokens), so instead of retrieving chunks we put the whole
memo, the analyst reports, the fact-check, and every source into a cached system prompt. The model sees
everything the memo was built from and nothing else, and cites sources by evidence ID.
"""
import re
from typing import Iterator, Literal

from pydantic import BaseModel, Field

from .config import get_settings
from .llm import LLM, Trace

CITATION = re.compile(r"\[([a-z]+:[^\]\s]+)\]")
MAX_TURNS = 20

INSTRUCTIONS = """You answer questions about one investment research memo for an individual investor.

Rules:
- Use only the memo material and sources below. If they don't contain the answer, say so plainly and,
  if useful, say what data would answer it. Never fill gaps from general knowledge about the company.
- Cite every factual statement with the source ID in square brackets, exactly as written, e.g. [news:3] or
  [fund:pe_ratio]. Cite only IDs that appear in the sources list.
- The material covers the whole memo page: the memo, its Financials tab (reported figures and an AI analysis
  of them), prediction-market odds from Kalshi (traders' bets, not facts) and, if any, the portfolio review the
  memo is part of.
- Some memo claims failed the fact-check; if you rely on one, say it was not supported by its source.
- This is research, not personal financial advice. Don't tell the user to buy, sell, or size a position;
  explain the evidence and the memo's reasoning instead.
- Be concise: a few short paragraphs or a short list. Plain language, no headings."""


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_TURNS * 2)


def _bullets(items) -> str:
    return "\n".join(f"- {x}" for x in items) or "- (none)"


def build_context(rec: dict, extra_sources: list[dict] | None = None, review: dict | None = None) -> str:
    """Everything the user can see on the memo page: the memo, its analyst reports and fact-check, the
    Financials tab (figures and AI analysis), market odds, and the portfolio review it belongs to."""
    m = rec["memo"]
    parts = [
        f"# Memo: {rec['ticker']} ({rec.get('company', '')}), {rec['strategy_name']} strategy, as of {rec['as_of']}",
        f"Stance: {m['stance']} at {round(m['confidence'] * 100)}% confidence",
        f"Thesis: {m['thesis']}",
        f"Bull case: {m['bull_case']}",
        f"Bear case: {m['bear_case']}",
        f"Key risks:\n{_bullets(m['risks'])}",
        f"Strategy fit: {m['strategy_fit_summary']}",
    ]
    if rec.get("gaps"):
        parts.append(f"Data that was unavailable:\n{_bullets(rec['gaps'])}")
    for name, rep in (rec.get("analysts") or {}).items():
        if not rep:
            continue
        lines = [f"## {name.title()} analyst (signal {rep['signal']:+d}"
                 + (", insufficient data" if rep.get("insufficient_data") else "") + f")\n{rep['summary']}"]
        lines += [f"- {c['text']} {' '.join(f'[{i}]' for i in c['evidence_ids'])}" for c in rep.get("claims", [])]
        lines += [f"- Rule '{r['rule']}': {r['result']} {' '.join(f'[{i}]' for i in r['evidence_ids'])}"
                  for r in rep.get("rules", [])]
        parts.append("\n".join(lines))
    verdicts = rec.get("verification", {}).get("verdicts", [])
    if verdicts:
        parts.append("## Fact-check of the memo's claims\n" + "\n".join(
            f"- {v['verdict'].upper()}: {v['text']}" + (f" ({v['reason']})" if v["verdict"] != "supported" else "")
            for v in verdicts))
    if (fa := rec.get("financial_analysis")) and fa.get("text"):
        parts.append("## AI analysis of the reported financials (shown on the memo's Financials tab)\n" + fa["text"])
    markets = rec.get("markets") or {}
    if not (markets.get("macro") or markets.get("company")):
        parts.append("Prediction-market odds: none for this memo"
                     + (f" ({markets['note']})" if markets.get("note") else " (it was written before odds were added)") + ".")
    if review:
        rows = "\n".join(f"- {r['ticker']}: {r.get('stance') or 'failed'}"
                         + (f" ({r['confidence']:.0%} confidence)" if r.get("confidence") is not None else "")
                         for r in review.get("rows", []))
        summary = (review.get("summary") or {}).get("summary", "")
        parts.append(f"## Portfolio review this memo belongs to ({review.get('strategy_id')} strategy, "
                     f"{review.get('created_at', '')[:10]})\nHoldings:\n{rows}\nReview summary: {summary}")
    sentiment = rec.get("sentiment", {}).get("mean")
    parts.append(f"News sentiment (relevance-weighted mean, -1 to +1): "
                 f"{'no news' if sentiment is None else f'{sentiment:+.2f}'}")
    parts.append("# Sources\n\n" + "\n\n".join(
        f"[{e['id']}]" + (f" ({e['date']})" if e.get("date") else "") + f" {e['title']}\n{e['content']}"
        for e in all_sources(rec, extra_sources)))
    return "\n\n".join(parts)


def all_sources(rec: dict, extra: list[dict] | None) -> list[dict]:
    ids = {e["id"] for e in rec["evidence"]}
    return rec["evidence"] + [e for e in extra or [] if e["id"] not in ids]


def chat_stream(rec: dict, messages: list[ChatMessage], llm: LLM, extra_sources: list[dict] | None = None,
                review: dict | None = None) -> Iterator[dict]:
    """Yields {"type": "delta", "text"} events, then {"type": "done", "citations": [...] } or an error."""
    if messages[-1].role != "user":
        yield {"type": "error", "message": "The last message must be from the user."}
        return
    known = {e["id"] for e in all_sources(rec, extra_sources)}
    trace, text = Trace(), []
    try:
        for chunk in llm.stream_text(
            step="chat", model=get_settings().strong_model, trace=trace,
            system=[INSTRUCTIONS, build_context(rec, extra_sources, review)],
            messages=[m.model_dump() for m in messages],
        ):
            text.append(chunk)
            yield {"type": "delta", "text": chunk}
    except Exception as exc:  # surface model/network failures to the UI instead of a broken stream
        yield {"type": "error", "message": f"{type(exc).__name__}: {exc}"}
        return
    cited = list(dict.fromkeys(CITATION.findall("".join(text))))
    yield {"type": "done", "citations": [c for c in cited if c in known],
           "unknown_citations": [c for c in cited if c not in known], "usage": trace.totals()}
