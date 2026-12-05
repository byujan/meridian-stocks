from fake_sources import AS_OF, install
from fakes import FakeLLM, default_responders

from app.agents.gather import gather
from app.agents.lead import LeadContext, build_tools, run_lead
from app.agents.schemas import AnalystReport, Claim, Memo
from app.evidence import EvidenceStore
from app.llm import Trace
from app.strategies import get_strategy


def _ctx(monkeypatch, gaps=None, insufficient=False):
    install(monkeypatch)
    ev = EvidenceStore()
    g = gather("TEST", AS_OF, ev)
    reports = {k: AnalystReport(summary=f"{k} summary", claims=[Claim(text="x", evidence_ids=["price:summary"])],
                                signal=1, insufficient_data=insufficient)
               for k in ("news", "fundamentals", "strategy")}
    return LeadContext(ticker="TEST", company="Test Corp", as_of=AS_OF, strategy=get_strategy("value"),
                       evidence=ev, reports=reports, filings=g.filings, gaps=gaps if gaps is not None else g.gaps)


def test_tools_add_citable_evidence(monkeypatch):
    ctx = _ctx(monkeypatch)
    tools = {t.name: t for t in build_tools(ctx)}
    out = tools["read_filing"].fn({"filing_id": "filing:8-K-2026-05-20", "section": "Risk Factors"})
    assert out.startswith("[filing:8-K-2026-05-20:text]") and "supply chain" in out
    assert ctx.evidence.get("filing:8-K-2026-05-20:text").kind == "filing"
    assert "Unknown filing_id" in tools["read_filing"].fn({"filing_id": "filing:nope"})
    assert "[peer:PEER]" in tools["peer_fundamentals"].fn({"peer_ticker": "peer"})
    assert "No additional news" in tools["search_news"].fn({"days": 90})  # fake returns same items


def test_run_lead_executes_script_and_cleans_memo(monkeypatch):
    ctx = _ctx(monkeypatch)
    llm = FakeLLM(default_responders(), tool_script=[("read_filing", {"filing_id": "filing:8-K-2026-05-20"})])
    seen = []
    memo = run_lead(llm, ctx, model="strong", trace=Trace(), max_tool_calls=3,
                    on_tool_call=lambda n, a: seen.append(n))
    assert seen == ["read_filing"] and memo.confidence == 0.8
    user = llm.calls[0]["user"]
    assert "News & Sentiment analyst" in user and "filing:8-K-2026-05-20" in user and "P/E ratio below 20" in user
    assert set(llm.calls[0]["tools"]) == {"read_filing", "search_news", "peer_fundamentals"}


def test_confidence_capped_when_data_missing(monkeypatch):
    memo = run_lead(FakeLLM(default_responders()), _ctx(monkeypatch, gaps=["news (no articles)"]),
                    model="strong", trace=Trace(), max_tool_calls=3)
    assert memo.confidence == 0.5
    memo = run_lead(FakeLLM(default_responders()), _ctx(monkeypatch, gaps=[], insufficient=True),
                    model="strong", trace=Trace(), max_tool_calls=3)
    assert memo.confidence == 0.5


def test_run_lead_drops_bogus_evidence_ids(monkeypatch):
    responders = default_responders()
    responders["Memo"] = lambda user: Memo(
        stance="Bullish", confidence=0.8, thesis="t", bull_case="b", bear_case="r", risks=[],
        strategy_fit_summary="s", claims=[Claim(text="Price is up.", evidence_ids=["price:summary", "bogus:99"])],
    )
    memo = run_lead(FakeLLM(responders), _ctx(monkeypatch, gaps=[]), model="strong", trace=Trace(), max_tool_calls=3)
    assert memo.claims[0].evidence_ids == ["price:summary"]


def test_low_confidence_not_raised_by_cap(monkeypatch):
    responders = default_responders()
    responders["Memo"] = lambda user: Memo(
        stance="Neutral", confidence=0.3, thesis="t", bull_case="b", bear_case="r", risks=[],
        strategy_fit_summary="s", claims=[Claim(text="x", evidence_ids=["price:summary"])],
    )
    memo = run_lead(FakeLLM(responders), _ctx(monkeypatch, gaps=["news (no articles)"]),
                    model="strong", trace=Trace(), max_tool_calls=3)
    assert memo.confidence == 0.3


def test_unread_filings_are_not_citable(monkeypatch):
    from app.agents.schemas import Claim, Memo

    ctx = _ctx(monkeypatch)
    memo = Memo(stance="Neutral", confidence=0.6, thesis="t", bull_case="b", bear_case="r", risks=[],
                strategy_fit_summary="s", claims=[Claim(text="CFO left.", evidence_ids=["filing:8-K-2026-05-20", "fund:revenue"])])
    llm = FakeLLM({**default_responders(), "Memo": lambda u: memo})
    out = run_lead(llm, ctx, model="strong", trace=Trace(), max_tool_calls=0)
    assert out.claims[0].evidence_ids == ["fund:revenue"]
    cite_section = llm.calls[0]["user"].split("Evidence you may cite:")[1].split("Filings you can open")[0]
    assert "[filing:8-K-2026-05-20]" not in cite_section and "[fund:revenue]" in cite_section
