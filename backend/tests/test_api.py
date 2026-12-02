import json

import pytest
from fake_sources import AS_OF, install
from fakes import FakeLLM, default_responders
from fastapi.testclient import TestClient

from app.api import app, get_llm


@pytest.fixture
def client(monkeypatch):
    install(monkeypatch)
    app.dependency_overrides[get_llm] = lambda: FakeLLM(default_responders())
    c = TestClient(app)
    assert c.post("/api/auth/register", json={"username": "tester", "password": "correct-horse"}).status_code == 200
    yield c
    app.dependency_overrides.clear()


def sse_events(text):
    return [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]


def test_health_and_strategies(client):
    assert client.get("/api/health").json() == {"ok": True}
    assert len(client.get("/api/strategies").json()) == 4
    r = client.put("/api/strategies/growth", json={"rules": ["Revenue growth above 25%"]})
    assert r.status_code == 200 and r.json()["rules"] == ["Revenue growth above 25%"]
    assert client.put("/api/strategies/nope", json={"rules": []}).status_code == 404


def test_research_stream_and_memo_endpoints(client):
    r = client.post("/api/research", json={"ticker": "test", "strategy_id": "value", "as_of": AS_OF})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = sse_events(r.text)
    assert events[0]["type"] == "step" and events[-1]["type"] == "memo"
    memo_id = events[-1]["memo_id"]
    listed = client.get("/api/memos").json()[0]
    assert listed["id"] == memo_id and (listed["rules_met"], listed["rules_total"]) == (1, 1)
    assert client.get(f"/api/memos/{memo_id}").json()["ticker"] == "TEST"
    assert client.get(f"/api/sentiment/{memo_id}").json()["mean"] == 0.5
    assert client.get("/api/memos/missing").status_code == 404


def test_research_validation(client):
    assert client.post("/api/research", json={"ticker": "NOPE", "strategy_id": "value"}).status_code == 400
    assert client.post("/api/research", json={"ticker": "TEST", "strategy_id": "nope"}).status_code == 400
    assert client.post("/api/research", json={"ticker": "TEST", "strategy_id": "value",
                                              "as_of": "2999-01-01"}).status_code == 400


def test_prices(client):
    rows = client.get("/api/prices/TEST", params={"as_of": AS_OF}).json()
    assert rows[-1]["date"] <= AS_OF


def test_prices_without_data_returns_404(client, monkeypatch):
    from app.data import prices

    monkeypatch.setattr(prices, "_download", lambda t, s, e: [])
    assert client.get("/api/prices/TEST", params={"as_of": AS_OF}).status_code == 404


def test_portfolio_crud_and_run(client):
    assert client.post("/api/portfolio/run", json={"strategy_id": "value"}).status_code == 400
    assert client.put("/api/portfolio", json={"holdings": [{"ticker": "NOPE"}]}).status_code == 400
    r = client.put("/api/portfolio", json={"holdings": [{"ticker": "test", "shares": 5}, {"ticker": "PEER"}]})
    assert r.json() == {"holdings": [{"ticker": "PEER", "shares": None}, {"ticker": "TEST", "shares": 5.0}]}
    events = sse_events(client.post("/api/portfolio/run", json={"strategy_id": "value", "as_of": AS_OF}).text)
    assert {e["ticker"] for e in events if e["type"] == "portfolio_row"} == {"TEST", "PEER"}
    assert events[-1]["type"] == "portfolio_summary"
