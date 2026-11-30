from types import SimpleNamespace

import app.pipeline as pipeline
from fake_sources import AS_OF, install
from fakes import FakeLLM, default_responders

from app import store
from app.pipeline import DISCLAIMER, run_research
from app.portfolio import run_portfolio


def test_research_end_to_end(monkeypatch):
    install(monkeypatch)
    llm = FakeLLM(default_responders(), tool_script=[("read_filing", {"filing_id": "filing:8-K-2026-05-20"})])
    events = list(run_research("test", "value", AS_OF, llm=llm))

    steps = [e["step"] for e in events if e["type"] == "step" and e["status"] == "done"]
    assert steps[:2] == ["gather", "sentiment"]
    assert {"analyst:news", "analyst:fundamentals", "analyst:strategy", "lead:tool", "lead", "verifier"} <= set(steps)

    final = events[-1]
    assert final["type"] == "memo"
    rec = final["record"]
    assert rec["ticker"] == "TEST" and rec["stance"] == "Bullish" and rec["confidence"] == 0.8
    assert rec["faithfulness"] == 0.5 and rec["low_reliability"] is True   # one claim has no evidence
    assert rec["disclaimer"] == DISCLAIMER and rec["sentiment"]["mean"] == 0.5
    assert any(e["id"] == "filing:8-K-2026-05-20:text" for e in rec["evidence"])
    assert rec["trace"]["totals"]["tool_calls"] == 1 and rec["price_series"][-1]["date"] <= AS_OF
    assert store.get_memo(final["memo_id"])["id"] == final["memo_id"]

    models = {c["step"]: c["model"] for c in llm.calls}
    assert models["sentiment"] == "claude-haiku-4-5" and models["lead"] == "claude-sonnet-4-5"


def test_research_unknown_ticker_and_strategy(monkeypatch):
    install(monkeypatch)
    llm = FakeLLM(default_responders())
    assert list(run_research("NOPE", "value", AS_OF, llm=llm))[-1]["type"] == "error"
    events = list(run_research("TEST", "nope", AS_OF, llm=llm))
    assert events == [{"type": "error", "message": "Unknown strategy 'nope'"}]


def test_research_llm_failure_becomes_error_event(monkeypatch):
    install(monkeypatch)
    responders = default_responders()
    responders["Memo"] = lambda u: (_ for _ in ()).throw(RuntimeError("model down"))
    events = list(run_research("TEST", "value", AS_OF, llm=FakeLLM(responders)))
    assert events[-1] == {"type": "error", "message": "RuntimeError: model down"}


def test_portfolio_runs_each_ticker_and_summarizes(monkeypatch):
    install(monkeypatch)
    events = list(run_portfolio(["TEST", "PEER", "NOPE"], "value", AS_OF, llm=FakeLLM(default_responders())))
    rows = {e["ticker"]: e for e in events if e["type"] == "portfolio_row"}
    assert rows["TEST"]["stance"] == "Bullish" and rows["PEER"]["memo_id"]
    assert "Unknown ticker" in rows["NOPE"]["error"]
    assert events[-1]["type"] == "portfolio_summary" and events[-1]["flagged"][0]["ticker"] == "TEST"
    assert any(e["type"] == "step" and e.get("ticker") == "PEER" for e in events)
    assert list(run_portfolio([], "value", llm=FakeLLM({})))[0]["type"] == "error"


def test_research_timeout_checked_after_verifier_saves_nothing(monkeypatch):
    install(monkeypatch)
    clock = {"late": False}
    monkeypatch.setattr(pipeline, "time", SimpleNamespace(monotonic=lambda: 1000.0 if clock["late"] else 0.0))
    responders = default_responders()
    verification = responders["Verification"]

    def slow_verifier(user):
        clock["late"] = True   # the run goes over the limit while the verifier is working
        return verification(user)

    responders["Verification"] = slow_verifier
    events = list(run_research("TEST", "value", AS_OF, llm=FakeLLM(responders)))
    assert events[-1]["type"] == "error" and "exceeded" in events[-1]["message"]
    assert not any(e["type"] == "memo" for e in events)
    assert store.list_memos() == []


def test_portfolio_worker_crash_still_yields_row(monkeypatch):
    install(monkeypatch)
    real_get_strategy = pipeline.strategies.get_strategy
    calls = {"n": 0}

    def flaky_get_strategy(sid):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("strategy store down")
        return real_get_strategy(sid)

    monkeypatch.setattr(pipeline.strategies, "get_strategy", flaky_get_strategy)
    events = list(run_portfolio(["TEST", "PEER"], "value", AS_OF, llm=FakeLLM(default_responders())))
    rows = [e for e in events if e["type"] == "portfolio_row"]
    assert sorted(r["ticker"] for r in rows) == ["PEER", "TEST"]
    assert sum("error" in r for r in rows) == 1
    assert "RuntimeError: strategy store down" in next(r["error"] for r in rows if "error" in r)
    assert events[-1]["type"] == "portfolio_summary"


def test_portfolio_summary_failure_still_ends_with_summary_event(monkeypatch):
    install(monkeypatch)
    responders = default_responders()
    responders["PortfolioSummary"] = lambda u: (_ for _ in ()).throw(RuntimeError("summary model down"))
    events = list(run_portfolio(["TEST"], "value", AS_OF, llm=FakeLLM(responders)))
    assert events[-1] == {"type": "portfolio_summary", "summary": "Summary unavailable (RuntimeError).", "flagged": []}
