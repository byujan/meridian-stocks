import pytest

from app import store
from app.data.cache import cached


def test_cache_roundtrip():
    assert store.cache_get("k") is None
    store.cache_set("k", {"a": [1, 2]})
    assert store.cache_get("k") == {"a": [1, 2]}


def test_cached_decorator_calls_underlying_once_per_args():
    calls = []

    @cached("demo")
    def f(x, as_of):
        calls.append((x, as_of))
        return {"x": x, "as_of": as_of}

    assert f(1, as_of="2026-01-02") == {"x": 1, "as_of": "2026-01-02"}
    assert f(1, as_of="2026-01-02") == {"x": 1, "as_of": "2026-01-02"}
    f(1, as_of="2026-01-03")
    assert calls == [(1, "2026-01-02"), (1, "2026-01-03")]


def test_cached_does_not_cache_exceptions():
    calls = []

    @cached("boom")
    def g():
        calls.append(1)
        raise RuntimeError("down")

    for _ in range(2):
        with pytest.raises(RuntimeError):
            g()
    assert len(calls) == 2


def test_memo_save_get_list():
    mid = store.save_memo(
        {"ticker": "AAPL", "strategy_id": "value", "as_of": "2026-06-15", "stance": "Bullish", "faithfulness": 0.9}
    )
    rec = store.get_memo(mid)
    assert rec["id"] == mid and rec["ticker"] == "AAPL" and "created_at" in rec
    rows = store.list_memos()
    assert rows[0]["id"] == mid and rows[0]["stance"] == "Bullish"
    assert store.get_memo("nope") is None


def test_holdings_replace_and_normalize():
    store.set_holdings("u1", [{"ticker": " msft ", "shares": None}, {"ticker": "aapl", "shares": 10}])
    assert store.get_holdings("u1") == [{"ticker": "AAPL", "shares": 10.0}, {"ticker": "MSFT", "shares": None}]
    assert store.get_holdings("u2") == []
    store.set_holdings("u1", [])
    assert store.get_holdings("u1") == []


def test_strategy_upsert_keeps_order():
    store.upsert_strategy({"id": "a", "name": "A", "description": "d", "rules": ["r1"]})
    store.upsert_strategy({"id": "b", "name": "B", "description": "d", "rules": ["r2"]})
    store.upsert_strategy({"id": "a", "name": "A", "description": "d2", "rules": ["r1", "r3"]})
    rows = store.list_strategy_rows()
    assert [r["id"] for r in rows] == ["a", "b"]
    assert store.get_strategy_row("a")["rules"] == ["r1", "r3"]


def test_older_database_gets_portfolio_links_backfilled():
    import json
    import sqlite3

    from app.config import get_settings

    store.save_memo({"id": "m1", "ticker": "TEST", "strategy_id": "value", "as_of": "2026-06-15"}, "u1")
    store.save_portfolio_run("r1", "u1", {"run_id": "r1", "rows": [{"ticker": "TEST", "memo_id": "m1"}]})
    # Simulate a database from before memos were linked to portfolio reviews.
    conn = sqlite3.connect(get_settings().app_db_path)
    conn.execute("ALTER TABLE memos DROP COLUMN portfolio_run_id")
    conn.commit()
    conn.close()
    assert store.list_memos("u1")[0]["portfolio_run_id"] == "r1"
    assert json.loads(json.dumps(store.get_memo("m1")))["portfolio_run_id"] == "r1"
