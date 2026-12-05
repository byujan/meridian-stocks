"""Fake SEC / Finnhub / yfinance responses. Every source includes data dated after AS_OF
so tests can prove nothing leaks past the as-of date."""
from datetime import date, datetime, timedelta, timezone

AS_OF = "2026-06-15"

TICKERS = {
    "0": {"cik_str": 123, "ticker": "TEST", "title": "Test Corp"},
    "1": {"cik_str": 456, "ticker": "PEER", "title": "Peer Inc"},
    "2": {"cik_str": 789, "ticker": "BRK-B", "title": "Berkshire Hathaway"},
}


def _fy(start, end, val, filed, form="10-K"):
    return {"start": start, "end": end, "val": val, "form": form, "filed": filed}


FACTS = {
    "facts": {
        "us-gaap": {
            "Revenues": {"units": {"USD": [
                _fy("2024-01-01", "2024-12-31", 100.0, "2025-02-15"),
                _fy("2025-01-01", "2025-12-31", 120.0, "2026-02-15"),
                _fy("2025-10-01", "2025-12-31", 35.0, "2026-02-15"),          # quarter inside a 10-K: ignored
                _fy("2026-01-01", "2026-12-31", 999.0, "2027-02-15"),         # filed after AS_OF: must not leak
                _fy("2023-01-01", "2023-12-31", 80.0, "2024-02-15"),
                _fy("2026-01-01", "2026-03-31", 33.0, "2026-05-01", "10-Q"),  # Q1 2026
                _fy("2025-01-01", "2025-03-31", 25.0, "2026-05-01", "10-Q"),  # Q1 2025, comparative in the same 10-Q
                _fy("2026-01-01", "2026-06-30", 70.0, "2026-08-01", "10-Q"),  # filed after AS_OF: must not leak
            ]}},
            "GrossProfit": {"units": {"USD": [
                _fy("2024-01-01", "2024-12-31", 40.0, "2025-02-15"),
                _fy("2025-01-01", "2025-12-31", 54.0, "2026-02-15"),
            ]}},
            "OperatingIncomeLoss": {"units": {"USD": [_fy("2025-01-01", "2025-12-31", 24.0, "2026-02-15")]}},
            "NetIncomeLoss": {"units": {"USD": [_fy("2025-01-01", "2025-12-31", 18.0, "2026-02-15")]}},
            "EarningsPerShareDiluted": {"units": {"USD/shares": [
                _fy("2025-01-01", "2025-12-31", 2.0, "2026-02-15"),
                _fy("2026-01-01", "2026-03-31", 0.6, "2026-05-01", "10-Q"),
                _fy("2025-01-01", "2025-03-31", 0.4, "2026-05-01", "10-Q"),
            ]}},
            "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
                _fy("2025-01-01", "2025-12-31", 30.0, "2026-02-15")]}},
            "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [
                _fy("2025-01-01", "2025-12-31", 10.0, "2026-02-15")]}},
            "CommonStockDividendsPerShareDeclared": {"units": {"USD/shares": [
                _fy("2024-01-01", "2024-12-31", 0.8, "2025-02-15"),
                _fy("2025-01-01", "2025-12-31", 1.0, "2026-02-15"),
            ]}},
            "Liabilities": {"units": {"USD": [
                {"end": "2025-12-31", "val": 50.0, "form": "10-K", "filed": "2026-02-15"},
                {"end": "2026-12-31", "val": 9999.0, "form": "10-K", "filed": "2027-02-15"},
            ]}},
            "StockholdersEquity": {"units": {"USD": [
                {"end": "2025-12-31", "val": 100.0, "form": "10-K", "filed": "2026-02-15"}]}},
            "CashAndCashEquivalentsAtCarryingValue": {"units": {"USD": [
                {"end": "2025-12-31", "val": 40.0, "form": "10-K", "filed": "2026-02-15"},
                {"end": "2026-03-31", "val": 45.0, "form": "10-Q", "filed": "2026-05-01"}]}},
        }
    }
}

SUBMISSIONS = {
    "filings": {
        "recent": {
            "accessionNumber": ["0001-26-000004", "0001-26-000003", "0001-26-000002", "0001-26-000001"],
            "filingDate": ["2026-07-01", "2026-05-20", "2026-05-01", "2026-02-15"],
            "form": ["8-K", "8-K", "10-Q", "10-K"],
            "primaryDocument": ["d.htm", "c.htm", "b.htm", "a.htm"],
        }
    }
}

_MDNA = " ".join(f"Revenue increased {i}% driven by strong demand in segment {i}." for i in range(1, 40))
FILING_HTML = ("<html><body><p>Cover page.</p><p>Item 1A. Risk Factors: supply chain risk.</p>"
               "<p>Item 7. Management's Discussion and Analysis</p><p>Table of contents entry.</p><p>Item 7A. Quantitative and Qualitative Disclosures</p>"
               f"<p>Item 7. Management\u2019s Discussion and Analysis of Financial Condition. {_MDNA}</p>"
               "<p>Item 7A. Quantitative and Qualitative Disclosures About Market Risk.</p></body></html>")


def _ts(y, m, d):
    return int(datetime(y, m, d, 12, tzinfo=timezone.utc).timestamp())


NEWS_RAW = [
    {"datetime": _ts(2026, 6, 10), "headline": "Test Corp beats estimates", "summary": "Revenue up 20%.",
     "source": "Wire", "url": "https://example.com/1"},
    {"datetime": _ts(2026, 6, 12), "headline": "Test Corp beats estimates", "summary": "Duplicate.",
     "source": "Wire", "url": "https://example.com/1b"},
    {"datetime": _ts(2026, 6, 1), "headline": "Test Corp names new CFO", "summary": "Leadership change.",
     "source": "Wire", "url": "https://example.com/2"},
    {"datetime": _ts(2026, 6, 20), "headline": "Test Corp stock soars after June 15", "summary": "Future!",
     "source": "Wire", "url": "https://example.com/future"},
]


def price_rows():
    start, rows = date(2025, 4, 1), []
    for i in range(520):  # through ~2026-09-02
        rows.append({"date": (start + timedelta(days=i)).isoformat(), "close": 100.0 + 0.1 * i, "volume": 1000})
    return rows


def fake_sec_get_json(url):
    if "company_tickers" in url:
        return TICKERS
    if "companyfacts" in url:
        return FACTS
    if "submissions" in url:
        return SUBMISSIONS
    raise AssertionError(f"unexpected SEC url {url}")


def install(monkeypatch):
    from app.data import http, prices

    monkeypatch.setattr(http, "sec_get_json", fake_sec_get_json)
    monkeypatch.setattr(http, "sec_get_text", lambda url: FILING_HTML)
    monkeypatch.setattr(http, "get_json", lambda url, params=None, headers=None: NEWS_RAW)
    monkeypatch.setattr(
        prices, "_download",
        lambda t, start, end: [r for r in price_rows() if start.isoformat() <= r["date"] < end.isoformat()],
    )
