import pytest
from fake_sources import AS_OF, install

from app.agents.gather import gather
from app.config import get_settings
from app.data.edgar import UnknownTicker
from app.evidence import EvidenceStore


def test_gather_builds_citable_evidence(monkeypatch):
    install(monkeypatch)
    ev = EvidenceStore()
    g = gather("TEST", AS_OF, ev)
    assert g.company == "Test Corp" and g.gaps == []
    ids = {e.id for e in ev.all()}
    assert {"price:summary", "price:spy", "fund:revenue", "fund:revenue_growth_yoy", "fund:pe_ratio",
            "news:0", "news:1", "filing:8-K-2026-05-20", "filing:10-K-2026-02-15"} <= ids
    assert g.filings["filing:8-K-2026-05-20"].endswith("/c.htm")
    pe = ev.get("fund:pe_ratio").content
    assert pe.startswith("P/E ratio") and "trailing-twelve-month" in pe and "2026-03-31" in pe
    assert {"fund:revenue_ttm", "fund:revenue_q_yoy", "fund:history", "filing:10-K-2026-02-15:mdna:1"} <= ids
    assert "segment" in ev.get("filing:10-K-2026-02-15:mdna:1").content
    assert max(e.date for e in ev.all() if e.date) <= AS_OF


def test_gather_records_gaps_instead_of_failing(monkeypatch):
    install(monkeypatch)
    monkeypatch.setenv("FINNHUB_API_KEY", "")
    get_settings.cache_clear()
    g = gather("TEST", AS_OF, EvidenceStore())
    assert any(gap.startswith("news") for gap in g.gaps)


def test_gather_unknown_ticker(monkeypatch):
    install(monkeypatch)
    with pytest.raises(UnknownTicker):
        gather("NOPE", AS_OF, EvidenceStore())


def test_gather_adds_gap_when_spy_benchmark_fails(monkeypatch):
    from app.data import prices
    install(monkeypatch)
    real = prices.get_price_history

    def flaky(ticker, as_of):
        if ticker == "SPY":
            raise RuntimeError("spy down")
        return real(ticker, as_of)

    monkeypatch.setattr(prices, "get_price_history", flaky)
    ev = EvidenceStore()
    g = gather("TEST", AS_OF, ev)
    assert g.gaps == ["benchmark SPY (unavailable)"] and not ev.has("price:spy") and ev.has("price:summary")
