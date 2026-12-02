import re

from app.agents.schemas import (AnalystReport, Claim, ClaimVerdict, FlaggedHolding, Memo, PortfolioSummary,
                                RuleCheck, SentimentBatch, SentimentItem, Verification)


class FakeLLM:
    """Implements the app.llm.LLM protocol without network calls."""

    def __init__(self, responders, tool_script=()):
        self.responders = responders
        self.tool_script = list(tool_script)
        self.calls = []

    def structured(self, *, step, model, system, user, schema, trace, max_tokens=4096):
        self.calls.append({"step": step, "model": model, "system": system, "user": user})
        return self.responders[schema.__name__](user)

    def agent_loop(self, *, step, model, system, user, tools, final_schema, max_tool_calls, trace,
                   on_tool_call=None, max_tokens=4096):
        self.calls.append({"step": step, "model": model, "system": system, "user": user,
                           "tools": [t.name for t in tools]})
        by_name = {t.name: t for t in tools}
        for name, args in self.tool_script[:max_tool_calls]:
            out = by_name[name].fn(args)
            trace.tool_calls.append({"step": step, "tool": name, "input": args, "output_chars": len(out)})
            if on_tool_call:
                on_tool_call(name, args)
        return self.responders[final_schema.__name__](user)

    def stream_text(self, *, step, model, system, messages, trace, max_tokens=2048):
        self.calls.append({"step": step, "model": model, "system": system, "messages": messages})
        yield from getattr(self, "chat_chunks", ["Revenue grew ", "20% [fund:revenue_growth_yoy] ", "per [made:up]."])


def sentiment_responder(user):
    ids = re.findall(r"^\[([^\]]+)\]", user, flags=re.M)
    return SentimentBatch(items=[SentimentItem(id=i, score=0.5, relevance=1.0, reason="positive") for i in ids])


def default_responders():
    return {
        "SentimentBatch": sentiment_responder,
        "AnalystReport": lambda user: AnalystReport(
            summary="Solid.", signal=1,
            claims=[Claim(text="Price trend is up.", evidence_ids=["price:summary", "bogus:1"])],
            rules=[RuleCheck(rule="P/E below 20", result="pass", evidence_ids=["fund:pe_ratio"])],
        ),
        "Memo": lambda user: Memo(
            stance="Bullish", confidence=0.8, thesis="Growing business.", bull_case="Growth.",
            bear_case="Valuation.", risks=["Competition"], strategy_fit_summary="Fits.",
            claims=[Claim(text="Revenue grew 20% year over year.", evidence_ids=["fund:revenue_growth_yoy"]),
                    Claim(text="An unsourced statement.", evidence_ids=[])],
        ),
        "Verification": lambda user: Verification(
            verdicts=[ClaimVerdict(index=i, verdict="supported", reason="ok") for i in range(2)]
        ),
        "PortfolioSummary": lambda user: PortfolioSummary(
            summary="Two holdings reviewed.", flagged=[FlaggedHolding(ticker="TEST", reason="Low reliability")]
        ),
    }
