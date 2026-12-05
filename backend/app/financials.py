"""The memo's Financials tab: SEC figures as of the memo date, and an AI analysis of them.

`financial_sources` turns the company's 10-K / 10-Q data into citable evidence items, using the same IDs as
the research pipeline (fund:revenue_ttm, fund:history, ...). Older memos were written before some of these
figures existed, so they are rebuilt here for the memo's date. The analysis and the memo chat both cite them.
"""
import re
from datetime import datetime, timezone
from typing import Iterator

from . import store
from .agents.gather import format_fundamentals, format_history
from .config import get_settings
from .data import edgar
from .llm import LLM, Trace

CITATION = re.compile(r"\[([a-z]+:[^\]\s]+)\]")

ANALYSIS_INSTRUCTIONS = """You are a senior equity analyst. Write an analysis of one company's reported financials
for an individual investor, using ONLY the figures and filing excerpts below.

Cover, in this order, as short paragraphs that each start with a bold lead-in (e.g. **Growth.**):
1. Growth: the multi-year revenue trend, the latest quarter against a year earlier, and whether the trailing twelve
   months are ahead of or behind the last fiscal year (accelerating or slowing).
2. Profitability: gross and operating margin levels and direction.
3. Cash and earnings quality: free cash flow against net income.
4. Balance sheet: cash, debt and leverage.
5. What management says: the main drivers and risks from the MD&A and risk-factor excerpts, if given.
6. What to watch: two or three figures that would change the picture in the next filings.

Rules:
- Cite every figure with its source ID in square brackets exactly as written, e.g. [fund:revenue_ttm].
- Arithmetic on cited figures is fine; show the inputs. Never use outside knowledge or figures not given.
- Say plainly when a figure is missing. No headings, no tables, no buy/sell advice. About 300-400 words."""


def financial_sources(rec: dict) -> list[dict]:
    """Evidence items (dicts) for the company's reported financials as of the memo date. The memo's own
    copies win when an ID already exists, so citations match what the memo was written from."""
    f = edgar.get_fundamentals(rec["ticker"], rec["as_of"])
    if not f.get("fiscal_year_end"):
        return []
    m = f["metrics"]
    last = rec["price_series"][-1]["close"] if rec.get("price_series") else None
    if last:
        eps, f["pe_basis"] = (m["eps_diluted_ttm"], "ttm") if m.get("eps_diluted_ttm") and f.get("ttm_end") \
            else (m.get("eps_diluted"), "annual")
        m["pe_ratio"] = last / eps if eps and eps > 0 else None
        m["dividend_yield"] = m["dividends_per_share"] / last if m.get("dividends_per_share") else None
    out = [{"id": f"fund:{key}", "kind": "fundamental", "title": line.split(":")[0], "content": line, "date": when}
           for key, line, when in format_fundamentals(f)]
    if hist := format_history(f):
        out.append({"id": "fund:history", "kind": "fundamental", "title": "Five-year annual results",
                    "content": hist, "date": f["filed"]})
    own = {e["id"]: e for e in rec.get("evidence", [])}
    merged = [own.get(e["id"], e) for e in out]
    excerpts = [e for e in rec.get("evidence", []) if e["kind"] == "filing" and e["id"].count(":") >= 2]
    return merged + excerpts


def render_sources(sources: list[dict]) -> str:
    return "\n\n".join(f"[{e['id']}]" + (f" ({e['date']})" if e.get("date") else "") + f" {e['title']}\n{e['content']}"
                       for e in sources)


def analysis_stream(rec: dict, llm: LLM, sources: list[dict]) -> Iterator[dict]:
    """Stream the analysis as {"type": "delta"} events, then save it on the memo and send {"type": "done"}."""
    if not sources:
        yield {"type": "error", "message": "No 10-K with structured financial data was filed by the memo's date."}
        return
    s = get_settings()
    trace, text = Trace(), []
    context = f"# {rec.get('company', rec['ticker'])} ({rec['ticker']}), figures as of {rec['as_of']}\n\n" + render_sources(sources)
    try:
        for chunk in llm.stream_text(step="financial_analysis", model=s.strong_model, trace=trace,
                                     system=[ANALYSIS_INSTRUCTIONS, context],
                                     messages=[{"role": "user", "content": "Write the analysis."}], max_tokens=1500):
            text.append(chunk)
            yield {"type": "delta", "text": chunk}
    except Exception as exc:
        yield {"type": "error", "message": f"{type(exc).__name__}: {exc}"}
        return
    body = "".join(text).strip()
    known = {e["id"] for e in sources}
    cited = list(dict.fromkeys(CITATION.findall(body)))
    analysis = {"text": body, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "model": s.strong_model, "citations": [c for c in cited if c in known],
                "unknown_citations": [c for c in cited if c not in known], "usage": trace.totals()}
    store.update_memo_record(rec["id"], {"financial_analysis": analysis})
    yield {"type": "done", "analysis": analysis}
