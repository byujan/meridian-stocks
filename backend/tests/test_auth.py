import json
import sqlite3

import pytest
from fake_sources import AS_OF, install
from fakes import FakeLLM, default_responders
from fastapi.testclient import TestClient

from app import auth, store
from app.api import app, get_llm
from app.config import get_settings

PW = "correct-horse"


@pytest.fixture
def make_client(monkeypatch):
    install(monkeypatch)
    auth._fails.clear()
    app.dependency_overrides[get_llm] = lambda: FakeLLM(default_responders())
    yield lambda: TestClient(app)
    app.dependency_overrides.clear()


def register(c, name="alice", pw=PW):
    return c.post("/api/auth/register", json={"username": name, "password": pw})


def test_password_hashing():
    h = auth.hash_password(PW)
    assert h.startswith("scrypt$") and PW not in h
    assert auth.verify_password(PW, h) and not auth.verify_password("wrong-pass", h)
    assert not auth.verify_password(PW, "garbage")


def test_protected_routes_need_sign_in(make_client):
    c = make_client()
    assert c.get("/api/health").status_code == 200
    for method, path in [("get", "/api/memos"), ("get", "/api/strategies"), ("get", "/api/portfolio"),
                         ("get", "/api/memos/x"), ("get", "/api/auth/me")]:
        assert getattr(c, method)(path).status_code == 401, path
    assert c.post("/api/research", json={"ticker": "TEST", "strategy_id": "value"}).status_code == 401
    assert c.post("/api/memos/x/chat", json={"messages": [{"role": "user", "content": "hi"}]}).status_code == 401


def test_register_login_logout(make_client):
    c = make_client()
    assert c.get("/api/auth/status").json() == {"has_users": False, "signup_allowed": True}
    r = register(c)
    assert r.status_code == 200 and r.json()["username"] == "alice" and "password_hash" not in r.json()
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert c.get("/api/auth/me").json()["username"] == "alice"
    assert register(make_client(), name="ALICE").status_code == 409  # usernames are case-insensitive
    assert register(make_client(), name="bob", pw="short").status_code == 422
    assert c.post("/api/auth/logout").status_code == 200
    assert c.get("/api/auth/me").status_code == 401
    c2 = make_client()
    assert c2.post("/api/auth/login", json={"username": "Alice", "password": PW}).status_code == 200
    assert c2.get("/api/memos").status_code == 200


def test_session_token_is_stored_hashed(make_client):
    c = make_client()
    register(c)
    token = c.cookies.get(auth.COOKIE)
    with sqlite3.connect(get_settings().app_db_path) as db:
        stored = [r[0] for r in db.execute("SELECT token_hash FROM sessions")]
    assert token and token not in stored and len(stored) == 1


def test_wrong_password_and_lockout(make_client):
    register(make_client())
    c = make_client()
    bad = {"username": "alice", "password": "wrong-password"}
    for _ in range(auth.MAX_FAILS):
        assert c.post("/api/auth/login", json=bad).status_code == 401
    assert c.post("/api/auth/login", json={"username": "alice", "password": PW}).status_code == 429
    assert c.post("/api/auth/login", json={"username": "nobody", "password": PW}).status_code == 401


def test_signup_can_be_closed_but_first_account_always_allowed(make_client, monkeypatch):
    monkeypatch.setenv("ALLOW_SIGNUP", "false")
    get_settings.cache_clear()
    assert register(make_client()).status_code == 200
    assert register(make_client(), name="bob").status_code == 403
    assert make_client().get("/api/auth/status").json() == {"has_users": True, "signup_allowed": False}


def test_users_only_see_their_own_data(make_client):
    a, b = make_client(), make_client()
    register(a), register(b, name="bob")
    r = a.post("/api/research", json={"ticker": "test", "strategy_id": "value", "as_of": AS_OF})
    memo_id = [json.loads(l[5:]) for l in r.text.splitlines() if l.startswith("data:")][-1]["memo_id"]
    assert [m["id"] for m in a.get("/api/memos").json()] == [memo_id]
    assert b.get("/api/memos").json() == []
    assert b.get(f"/api/memos/{memo_id}").status_code == 404
    assert b.post(f"/api/memos/{memo_id}/chat", json={"messages": [{"role": "user", "content": "hi"}]}).status_code == 404
    a.put("/api/portfolio", json={"holdings": [{"ticker": "TEST"}]})
    assert b.get("/api/portfolio").json() == {"holdings": []}


def test_first_account_claims_existing_data(make_client):
    old = store.save_memo({"ticker": "AAPL", "strategy_id": "value", "as_of": AS_OF, "stance": "Bearish"})
    with store.connect() as db:
        db.execute("INSERT INTO holdings (ticker, shares) VALUES ('AAPL', 3)")
    a = make_client()
    register(a)
    assert [m["id"] for m in a.get("/api/memos").json()] == [old]
    assert a.get("/api/portfolio").json() == {"holdings": [{"ticker": "AAPL", "shares": 3.0}]}
    b = make_client()
    register(b, name="bob")
    assert b.get("/api/memos").json() == []
