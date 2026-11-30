from fake_sources import AS_OF, install
from fakes import FakeLLM, default_responders

from app.agents.analysts import AnalystContext, run_analyst
from app.agents.gather import gather
from app.evidence import EvidenceStore
from app.llm import Trace
from app.strategies import get_strategy, list_strategies, update_strategy


def _ctx(monkeypatch):
    install(monkeypatch)
    ev = EvidenceStore()
    gather("TEST", AS_OF, ev)
    return AnalystContext(ticker="TEST", company="Test Corp", as_of=AS_OF, evidence=ev,
                          sentiment_note="Weighted mean 0.5 over 2 items.", strategy=get_strategy("value"))


def test_strategies_seeded_and_editable():
    assert [s["id"] for s in list_strategies()] == ["value", "growth", "momentum", "dividend"]
    updated = update_strategy("value", ["P/E below 15", "  "])
    assert updated["rules"] == ["P/E below 15"] and get_strategy("value")["rules"] == ["P/E below 15"]
    assert update_strategy("nope", ["x"]) is None


def test_strategy_analyst_prompt_and_cleanup(monkeypatch):
    llm = FakeLLM(default_responders())
    report = run_analyst(llm, "strategy", _ctx(monkeypatch), model="fast", trace=Trace())
    user = llm.calls[0]["user"]
    assert "P/E ratio" in user and "[news:0]" in user and "Rules:" in user and AS_OF in llm.calls[0]["system"]
    assert report.claims[0].evidence_ids == ["price:summary"]          # bogus:1 dropped
    assert report.rules[0].evidence_ids == ["fund:pe_ratio"]


def test_news_analyst_sees_only_news_and_has_no_rules(monkeypatch):
    llm = FakeLLM(default_responders())
    report = run_analyst(llm, "news", _ctx(monkeypatch), model="fast", trace=Trace())
    user = llm.calls[0]["user"]
    assert "[news:0]" in user and "[fund:revenue]" not in user and "Weighted mean 0.5" in user
    assert report.rules == []
