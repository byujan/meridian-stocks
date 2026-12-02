import json

import pytest
from fake_sources import AS_OF, install
from fakes import FakeLLM, default_responders
from fastapi.testclient import TestClient

from app.api import app, get_llm
from app.chat import build_context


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
    r = client.post("/api/research", json={"ticker": "test", "strategy_id": "value", "as_of": AS_OF})
    return events(r.text)[-1]["memo_id"]


def test_chat_streams_answer_and_checks_citations(client, fake):
    memo_id = make_memo(client)
    r = client.post(f"/api/memos/{memo_id}/chat", json={"messages": [{"role": "user", "content": "Why bullish?"}]})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    evs = events(r.text)
    assert "".join(e["text"] for e in evs if e["type"] == "delta").startswith("Revenue grew 20%")
    done = evs[-1]
    assert done["type"] == "done"
    assert done["citations"] == ["fund:revenue_growth_yoy"] and done["unknown_citations"] == ["made:up"]
    call = fake.calls[-1]
    assert call["step"] == "chat" and call["messages"] == [{"role": "user", "content": "Why bullish?"}]


def test_context_includes_memo_and_every_source(client):
    memo_id = make_memo(client)
    rec = client.get(f"/api/memos/{memo_id}").json()
    ctx = build_context(rec)
    assert rec["memo"]["thesis"] in ctx and "Fact-check" in ctx
    assert all(f"[{e['id']}]" in ctx for e in rec["evidence"])


def test_chat_rejects_bad_requests(client):
    memo_id = make_memo(client)
    assert client.post("/api/memos/missing/chat", json={"messages": [{"role": "user", "content": "hi"}]}).status_code == 404
    assert client.post(f"/api/memos/{memo_id}/chat", json={"messages": []}).status_code == 422
    r = client.post(f"/api/memos/{memo_id}/chat", json={"messages": [{"role": "assistant", "content": "hi"}]})
    assert events(r.text)[-1]["type"] == "error"


def test_chat_reports_model_failure(client, fake):
    memo_id = make_memo(client)

    def boom(**_):
        raise RuntimeError("model down")
        yield  # pragma: no cover

    fake.stream_text = boom
    r = client.post(f"/api/memos/{memo_id}/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    assert events(r.text)[-1] == {"type": "error", "message": "RuntimeError: model down"}
