import pytest

from app.data import prices
from app.evidence import Evidence, EvidenceStore


def test_history_never_returns_rows_after_as_of(monkeypatch):
    rows = [
        {"date": "2026-06-14", "close": 1.0, "volume": 1},
        {"date": "2026-06-15", "close": 2.0, "volume": 1},
        {"date": "2026-06-16", "close": 3.0, "volume": 1},
    ]
    monkeypatch.setattr(prices, "_download", lambda t, s, e: rows)
    out = prices.get_price_history("AAPL", "2026-06-15")
    assert [r["date"] for r in out] == ["2026-06-14", "2026-06-15"]


def test_summarize_prices():
    rows = [{"date": f"d{i:03d}", "close": 100.0 + i, "volume": 0} for i in range(300)]
    s = prices.summarize_prices(rows)
    assert s["last_close"] == 399.0
    assert s["return_1m"] == pytest.approx(399 / 378 - 1)
    assert s["ma_200"] == pytest.approx(299.5)
    assert s["pct_below_52w_high"] == 0.0
    assert s["volatility_annual"] > 0


def test_summarize_prices_too_short():
    assert prices.summarize_prices([{"date": "d", "close": 1.0, "volume": 0}]) is None


def test_evidence_store_ids_and_render():
    ev = EvidenceStore()
    assert ev.add(Evidence(id="news:0", kind="news", title="Headline", content="Body", date="2026-06-01")) == "news:0"
    assert ev.add(Evidence(id="news:0", kind="news", title="Other", content="Body2")) == "news:0-2"
    ev.add(Evidence(id="price:summary", kind="price", title="P", content="x" * 2000))
    assert ev.has("news:0-2") and not ev.has("news:9")
    assert [e.id for e in ev.by_kind("news")] == ["news:0", "news:0-2"]
    text = ev.render(kinds=["news"])
    assert "[news:0] (2026-06-01) Headline\nBody" in text and "price:summary" not in text
    assert len(ev.render(ids=["price:summary"], max_chars=100)) < 150
    assert EvidenceStore().render() == "(no evidence)"
