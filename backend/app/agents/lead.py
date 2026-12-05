from dataclasses import dataclass
from typing import Callable

from ..data import edgar, news
from ..evidence import Evidence, EvidenceStore
from ..llm import LLM, ToolSpec, Trace
from .analysts import TITLES
from .gather import format_fundamentals
from .schemas import AnalystReport, Memo

SYSTEM = """You are the lead analyst on an investment research team. You write a research memo for an individual
investor who follows the {strategy} strategy. Today is {as_of}; ignore anything you may know after this date.

First decide whether anything the analysts reported needs checking. You may call up to {budget} research tools
(e.g. read the 8-K behind a news item, widen the news window, compare a peer's fundamentals). Then call submit_memo.

Memo rules:
- stance is whether the stock fits the {strategy} strategy right now: Bullish, Neutral or Bearish.
- confidence (0-1) reflects how strong the evidence is and how much the analysts agree.
- claims: 6-12 statements covering every factual statement in thesis, bull_case and bear_case. Each cites evidence
  IDs exactly as shown. Never cite an ID that does not appear in the evidence or tool results.

How to write claims (a strict fact-checker reads each claim next to ONLY the evidence it cites):
- One fact per claim, or a few facts from the same source. Split anything longer.
- State figures exactly as the source gives them, with the period they cover (e.g. "trailing twelve months",
  "quarter ending 2026-09-30"). Cite every source a number comes from.
- Arithmetic is fine only on figures you cite (a ratio, a change between two cited values); show both inputs.
- Keep interpretation, predictions and comparisons the sources don't make out of claims. Put judgment such as
  "growth is accelerating" or "fairly valued versus peers" in thesis, bull_case or bear_case, backed by claims
  that state the underlying numbers.
- Strategy thresholds (e.g. "P/E below 20") come from the rules above; you may name them in a claim.
- Filings listed as "not read" contain no text yet. To cite one, open it with read_filing and cite the
  resulting ":text" ID. Never cite a filing you haven't read.
- Prediction-market odds (market:... evidence, from Kalshi) are what traders are betting on, such as the next
  Fed decision or the company's next EPS. Use them as expectations for the outlook, and say so; never state a
  forecast as fact.
- This is research, not personalized financial advice: never tell the reader to buy or sell."""


def _unread(e: Evidence) -> bool:
    """A filing listing whose text hasn't been fetched: there is nothing in it to support a claim."""
    return e.kind == "filing" and "Text not read yet" in e.content


@dataclass
class LeadContext:
    ticker: str
    company: str
    as_of: str
    strategy: dict
    evidence: EvidenceStore
    reports: dict[str, AnalystReport]
    filings: dict[str, str]
    gaps: list[str]


def build_tools(ctx: LeadContext) -> list[ToolSpec]:
    def read_filing(args: dict) -> str:
        fid = args.get("filing_id", "")
        url = ctx.filings.get(fid)
        if url is None:
            return f"Unknown filing_id '{fid}'. Available: {', '.join(ctx.filings) or 'none'}"
        form = "8-K" if fid.startswith("filing:8-K") else None
        text = edgar.get_filing_text(url, args.get("section"), form=form)[:6000]
        eid = ctx.evidence.add(Evidence(id=f"{fid}:text", kind="filing", title=f"Text of {fid}", content=text,
                                        date=ctx.evidence.get(fid).date if ctx.evidence.has(fid) else None, url=url))
        return f"[{eid}]\n{text}"

    def search_news(args: dict) -> str:
        days = max(7, min(180, int(args.get("days", 90))))
        known = {e.title.lower() for e in ctx.evidence.by_kind("news")}
        start = len(ctx.evidence.by_kind("news"))
        added = []
        for item in news.get_news(ctx.ticker, ctx.as_of, days=days, limit=60):
            if item["headline"].lower() in known:
                continue
            known.add(item["headline"].lower())
            added.append(ctx.evidence.add(Evidence(
                id=f"news:{start + len(added)}", kind="news", title=item["headline"],
                content=item["summary"] or item["headline"], date=item["date"], url=item["url"])))
        return ctx.evidence.render(ids=added, max_chars=400) if added else "No additional news in that window."

    def peer_fundamentals(args: dict) -> str:
        f = edgar.get_fundamentals(args["peer_ticker"], ctx.as_of)
        lines = [line for _, line, _ in format_fundamentals(f)] if f.get("fiscal_year_end") else []
        content = f"{f['company']} ({f['ticker']}):\n" + ("\n".join(lines) or "No annual data filed before as-of date.")
        eid = ctx.evidence.add(Evidence(id=f"peer:{f['ticker']}", kind="fundamental",
                                        title=f"Peer fundamentals: {f['ticker']}", content=content, date=f.get("filed")))
        return f"[{eid}]\n{content}"

    return [
        ToolSpec("read_filing", "Read the text of one SEC filing listed in the evidence (optionally jump to a section).",
                 {"type": "object", "properties": {
                     "filing_id": {"type": "string", "description": "e.g. filing:8-K-2026-05-20"},
                     "section": {"type": "string", "description": "Optional phrase to jump to, e.g. 'Risk Factors'"}},
                  "required": ["filing_id"]}, read_filing),
        ToolSpec("search_news", "Fetch company news over a longer window (7-180 days before the as-of date).",
                 {"type": "object", "properties": {"days": {"type": "integer", "minimum": 7, "maximum": 180}},
                  "required": ["days"]}, search_news),
        ToolSpec("peer_fundamentals", "Get annual fundamentals for a peer company, as of the same date.",
                 {"type": "object", "properties": {"peer_ticker": {"type": "string"}},
                  "required": ["peer_ticker"]}, peer_fundamentals),
    ]


def _render_reports(reports: dict[str, AnalystReport]) -> str:
    parts = []
    for key, r in reports.items():
        flag = ", INSUFFICIENT DATA" if r.insufficient_data else ""
        lines = [f"## {TITLES[key]} analyst (signal {r.signal:+d}{flag})", r.summary]
        lines += [f"- {c.text} [{', '.join(c.evidence_ids)}]" for c in r.claims]
        lines += [f"- Rule: {x.rule} -> {x.result} [{', '.join(x.evidence_ids)}]" for x in r.rules]
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def run_lead(llm: LLM, ctx: LeadContext, *, model: str, trace: Trace, max_tool_calls: int,
             on_tool_call: Callable[[str, dict], None] | None = None) -> Memo:
    rules = "\n".join(f"- {r}" for r in ctx.strategy["rules"])
    user = "\n\n".join([
        f"Company: {ctx.company} ({ctx.ticker}). As-of date: {ctx.as_of}.",
        f"Strategy: {ctx.strategy['name']} — {ctx.strategy['description']}\nRules:\n{rules}",
        f"Data gaps: {'; '.join(ctx.gaps) or 'none'}",
        "Analyst reports:\n" + _render_reports(ctx.reports),
        "Evidence you may cite:\n" + ctx.evidence.render(ids=[e.id for e in ctx.evidence.all() if not _unread(e)],
                                                        max_chars=400),
        f"Filings you can open with read_filing: {', '.join(ctx.filings) or 'none'}",
    ])
    memo = llm.agent_loop(
        step="lead", model=model,
        system=SYSTEM.format(strategy=ctx.strategy["name"], as_of=ctx.as_of, budget=max_tool_calls),
        user=user, tools=build_tools(ctx), final_schema=Memo, max_tool_calls=max_tool_calls,
        trace=trace, on_tool_call=on_tool_call,
    )
    for claim in memo.claims:  # drop IDs that don't exist or are filings nobody opened
        claim.evidence_ids = [i for i in claim.evidence_ids if ctx.evidence.has(i) and not _unread(ctx.evidence.get(i))]
    if ctx.gaps or any(r.insufficient_data for r in ctx.reports.values()):
        memo.confidence = min(memo.confidence, 0.5)
    return memo
