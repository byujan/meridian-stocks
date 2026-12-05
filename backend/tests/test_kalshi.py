from datetime import datetime, timezone

import pytest
from fake_sources import AS_OF, install

from app.agents.gather import gather
from app.data import http, kalshi
from app.evidence import EvidenceStore

TODAY = datetime.now(timezone.utc).date().isoformat()


def _m(label, bid, ask, last="0.5", volume="5000", status="active", close="2026-12-09T18:59:00Z"):
    return {"ticker": label, "yes_sub_title": label, "yes_bid_dollars": bid, "yes_ask_dollars": ask,
            "last_price_dollars": last, "volume_fp": volume, "status": status, "close_time": close}


SERIES = {"series": [
    {"ticker": "KXTESTEPS", "title": "Test Corp GAAP diluted EPS"},
    {"ticker": "KXTESTCEO", "title": "Next Test Corp CEO"},
    {"ticker": "KXEARNINGSMENTIONTEST", "title": "Test Corp earnings mention"},
    {"ticker": "KXOTHER", "title": "Unrelated company KPI"},
]}
EVENTS = {
    "KXFEDDECISION": {"events": [{"event_ticker": "KXFEDDECISION-26DEC", "title": "Fed decision in Dec 2026?", "markets": [
        _m("Hike 25bps", "0.95", "0.97"), _m("Fed maintains rate", "0.01", "0.03"), _m("Cut 25bps", "0", "0.02", last="0.01")]}]},
    "KXTESTEPS": {"events": [{"event_ticker": "KXTESTEPS-26Q4", "title": "Test Corp EPS in Q4 2026", "markets": [
        _m("Above $1.00", "0.97", "0.99"), _m("Above $1.10", "0.80", "0.82"), _m("Above $1.20", "0.55", "0.57"),
        _m("Above $1.30", "0.30", "0.32"), _m("Above $1.40", "0.10", "0.12"), _m("Above $1.50", "0.02", "0.04")]}]},
    "KXTESTCEO": {"events": [{"event_ticker": "KXTESTCEO-27", "title": "Next Test Corp CEO", "markets": [
        _m("Someone", "0.1", "0.2", volume="10")]}]},  # too thin to use
}


@pytest.fixture
def fake_kalshi(monkeypatch):
    calls = []

    def get(url, params=None):
        calls.append((url, params))
        if url.endswith("/series"):
            return SERIES
        return EVENTS.get(params["series_ticker"], {"events": []})

    monkeypatch.setattr(http, "kalshi_get_json", get)
    return calls


def test_ladder_is_trimmed_to_the_central_estimate():
    e = kalshi._summarize(EVENTS["KXTESTEPS"]["events"][0])
    assert e["ladder"] and [o["label"] for o in e["outcomes"]] == ["Above $1.10", "Above $1.20", "Above $1.30", "Above $1.40"]
    assert e["outcomes"][1]["prob"] == pytest.approx(0.56)  # bid/ask midpoint


def test_outcomes_use_last_price_when_the_spread_is_wide():
    assert kalshi._prob(_m("x", "0.10", "0.40", last="0.33")) == 0.33
    assert kalshi._summarize({"event_ticker": "E", "title": "t", "markets": [_m("x", "0.1", "0.2", volume="10")]}) is None


def test_past_dates_get_no_market_data(fake_kalshi):
    assert kalshi.get_market_context("TEST", "Test Corp", AS_OF, "2026-06-15T12") == \
        {"as_of_time": None, "macro": [], "company": []}
    assert fake_kalshi == []  # nothing is fetched, so a backtest can't see later prices


def test_live_context_matches_the_company(fake_kalshi):
    ctx = kalshi.get_market_context("TEST", "Test Corp", TODAY, "2026-12-05T17")
    assert [e["event"] for e in ctx["macro"]] == ["KXFEDDECISION-26DEC"]
    assert [e["event"] for e in ctx["company"]] == ["KXTESTEPS-26Q4"]  # CEO market too thin, mention market skipped
    queried = [p["series_ticker"] for _, p in fake_kalshi if p and "series_ticker" in p]
    assert "KXEARNINGSMENTIONTEST" not in queried and "KXOTHER" not in queried
    text = kalshi.describe(ctx["macro"][0], ctx["as_of_time"])
    assert "Hike 25bps: 96%" in text and "2026-12-05T17:00Z" in text


def test_gather_adds_market_evidence_only_for_live_memos(monkeypatch, fake_kalshi):
    install(monkeypatch)
    monkeypatch.setattr(http, "kalshi_get_json", lambda url, params=None:
                        SERIES if url.endswith("/series") else EVENTS.get(params["series_ticker"], {"events": []}))
    past = EvidenceStore()
    g = gather("TEST", AS_OF, past)
    assert not past.by_kind("market") and "only available" in g.markets["note"] and g.gaps == []
    monkeypatch.setattr(kalshi, "is_live", lambda as_of: True)
    live = EvidenceStore()
    g = gather("TEST", AS_OF, live)
    ids = [e.id for e in live.by_kind("market")]
    assert ids == ["market:kxfeddecision-26dec", "market:kxtesteps-26q4"]
    assert g.markets["company"][0]["evidence_id"] == "market:kxtesteps-26q4"
    assert live.get(ids[1]).url == "https://kalshi.com/markets/kxtesteps"


def test_bad_market_data_does_not_fail_the_memo(monkeypatch):
    install(monkeypatch)
    monkeypatch.setattr(kalshi, "is_live", lambda as_of: True)
    monkeypatch.setattr(kalshi, "get_market_context", lambda *a: {"as_of_time": "x", "macro": [{"event": "E"}], "company": []})
    ev = EvidenceStore()
    g = gather("TEST", AS_OF, ev)
    assert not ev.by_kind("market") and "unavailable" in g.markets["note"] and g.gaps == []
