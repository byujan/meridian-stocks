import json

import pytest
from fake_sources import AS_OF, install
from fakes import FakeLLM, default_responders
from fastapi.testclient import TestClient

from app import store
from app.api import app, get_llm
from app.chat import build_context
from app.financials import financial_sources


@pytest.fixture
def fake():
    return FakeLLM(default_responders())


@pytest.fixture
def client(monkeypatch, fake):
    install(monkeypatch)
    app.dependency_overrides[get_llm] = lambda: fake
    c = TestClient(app)
    assert c.post("/api/auth/register", json={"username": "tester", "password": "correct-horse"}).status_code == 200
    yield c
    app.dependency_overrides.clear()


def events(text):
    return [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]


def make_memo(client):
    return events(client.post("/api/research", json={"ticker": "test", "strategy_id": "value", "as_of": AS_OF}).text)[-1]["memo_id"]


def test_financial_sources_rebuild_figures_for_older_memos(client):
    rec = store.get_memo(make_memo(client))
    old = {**rec, "evidence": [e for e in rec["evidence"] if not e["id"].startswith("fund:")]}  # before these existed
    ids = {e["id"] for e in financial_sources(old)}
    assert {"fund:revenue_ttm", "fund:revenue_q_yoy", "fund:history", "fund:pe_ratio"} <= ids
    mine = next(e for e in rec["evidence"] if e["id"] == "fund:revenue")
    assert next(e for e in financial_sources(rec) if e["id"] == "fund:revenue") == mine  # the memo's own copy wins


def test_financials_endpoint_returns_sources(client):
    body = client.get(f"/api/memos/{make_memo(client)}/financials").json()
    assert body["fundamentals"]["metrics"]["revenue_ttm"] == 128.0 and body["filings"]
    assert any(s["id"] == "fund:history" for s in body["sources"])
    assert client.get("/api/memos/missing/financials").status_code == 404


def test_analysis_is_streamed_and_saved_on_the_memo(client, fake):
    memo_id = make_memo(client)
    fake.chat_chunks = ["**Growth.** Revenue rose to $128 [fund:revenue_ttm] ", "and [made:up]."]
    evs = events(client.post(f"/api/memos/{memo_id}/financials/analysis").text)
    assert "".join(e["text"] for e in evs if e["type"] == "delta").startswith("**Growth.**")
    done = evs[-1]["analysis"]
    assert done["citations"] == ["fund:revenue_ttm"] and done["unknown_citations"] == ["made:up"]
    saved = client.get(f"/api/memos/{memo_id}").json()["financial_analysis"]
    assert saved["text"] == done["text"]
    system = fake.calls[-1]["system"]
    assert "[fund:revenue_ttm]" in system[1] and "What to watch" in system[0]


def test_chat_sees_financials_analysis_and_portfolio_review(client, fake):
    client.put("/api/portfolio", json={"holdings": [{"ticker": "TEST"}]})
    run = events(client.post("/api/portfolio/run", json={"strategy_id": "value", "as_of": AS_OF}).text)
    memo_id = next(e for e in run if e["type"] == "portfolio_row")["memo_id"]
    store.update_memo_record(memo_id, {"financial_analysis": {"text": "Margins widened [fund:gross_margin]."}})
    fake.chat_chunks = ["TTM revenue was $128 [fund:revenue_ttm]."]
    evs = events(client.post(f"/api/memos/{memo_id}/chat", json={"messages": [{"role": "user", "content": "Growth?"}]}).text)
    assert evs[-1]["citations"] == ["fund:revenue_ttm"] and evs[-1]["unknown_citations"] == []
    ctx = fake.calls[-1]["system"][1]
    assert "Margins widened" in ctx and "Portfolio review this memo belongs to" in ctx and "- TEST:" in ctx
    assert "Prediction-market odds: none for this memo" in ctx


def test_build_context_lists_market_odds_as_sources():
    rec = {"ticker": "T", "company": "T Inc", "strategy_name": "Value", "as_of": AS_OF,
           "memo": {"stance": "Neutral", "confidence": 0.5, "thesis": "t", "bull_case": "b", "bear_case": "r",
                    "risks": [], "strategy_fit_summary": "s"},
           "markets": {"macro": [{"event": "E"}], "company": []},
           "evidence": [{"id": "market:e", "kind": "market", "title": "Fed", "content": "Hike 25bps: 96%", "date": AS_OF}]}
    ctx = build_context(rec)
    assert "[market:e]" in ctx and "Hike 25bps: 96%" in ctx and "none for this memo" not in ctx
