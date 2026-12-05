from dataclasses import dataclass

from ..evidence import EvidenceStore
from ..llm import LLM, Trace
from .schemas import AnalystReport

ANALYST_KEYS = ("news", "fundamentals", "strategy")
TITLES = {"news": "News & Sentiment", "fundamentals": "Fundamentals", "strategy": "Strategy Fit"}
KINDS = {"news": ["news", "market"], "fundamentals": ["fundamental", "price", "filing"], "strategy": ["fundamental", "price", "news"]}
FOCUS = {
    "news": "Identify the 3-6 most important recent developments, what they mean for the business, and how "
            "sentiment is trending. Ignore items that are not really about this company. If prediction-market "
            "odds are given (market:...), say what traders expect for the economy and for the company, and how "
            "that bears on the stock; they are traders' expectations, not facts.",
    "fundamentals": "Assess financial health, growth, profitability and valuation from the reported figures and "
                    "price data. Compare the latest quarter and trailing twelve months with the last fiscal year to "
                    "say whether results are improving or slowing, and use the five-year history for the trend. "
                    "Use the 10-K and 10-Q excerpts for management's own explanation of results, outlook and the "
                    "main risks. Say plainly which figures are missing.",
    "strategy": "Check the stock against EVERY strategy rule listed. For each rule return result pass, fail or "
                "unknown (unknown when the evidence needed is missing) with the evidence IDs used. Then summarize "
                "the overall fit in the summary.",
}
SYSTEM = """You are the {title} analyst on an investment research team writing for an individual investor.
Today is {as_of}. You know nothing that happened after {as_of}; do not use outside knowledge.
Use ONLY the evidence provided. Every claim must cite at least one evidence ID exactly as shown in square
brackets (without the brackets), e.g. "news:3" or "fund:revenue". Never invent numbers.
If the evidence is too thin to judge, set insufficient_data to true and explain in the summary.
signal: -2 strongly negative, -1 negative, 0 neutral or mixed, 1 positive, 2 strongly positive for shareholders."""


@dataclass
class AnalystContext:
    ticker: str
    company: str
    as_of: str
    evidence: EvidenceStore
    sentiment_note: str
    strategy: dict


def _user_prompt(key: str, ctx: AnalystContext) -> str:
    parts = [f"Company: {ctx.company} ({ctx.ticker}). As-of date: {ctx.as_of}.", f"Task: {FOCUS[key]}"]
    if key in ("news", "strategy"):
        parts.append(f"News sentiment (scored by our model): {ctx.sentiment_note}")
    if key == "strategy":
        rules = "\n".join(f"- {r}" for r in ctx.strategy["rules"])
        parts.append(f"Strategy: {ctx.strategy['name']} — {ctx.strategy['description']}\nRules:\n{rules}")
    max_chars = 300 if key == "strategy" else 1300 if key == "fundamentals" else 800
    parts.append("Evidence:\n" + ctx.evidence.render(kinds=KINDS[key], max_chars=max_chars))
    return "\n\n".join(parts)


def run_analyst(llm: LLM, key: str, ctx: AnalystContext, *, model: str, trace: Trace) -> AnalystReport:
    report = llm.structured(
        step=f"analyst:{key}", model=model, system=SYSTEM.format(title=TITLES[key], as_of=ctx.as_of),
        user=_user_prompt(key, ctx), schema=AnalystReport, trace=trace,
    )
    for claim in report.claims:
        claim.evidence_ids = [i for i in claim.evidence_ids if ctx.evidence.has(i)]
    for rule in report.rules:
        rule.evidence_ids = [i for i in rule.evidence_ids if ctx.evidence.has(i)]
    if key != "strategy":
        report.rules = []
    return report
