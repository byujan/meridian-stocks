"""The most important test in the repo: no tool may return information dated after as_of."""
from fake_sources import AS_OF, install

from app.data import edgar, news, prices


def test_no_tool_returns_data_after_as_of(monkeypatch):
    install(monkeypatch)

    rows = prices.get_price_history("TEST", AS_OF)
    assert rows and max(r["date"] for r in rows) <= AS_OF

    items = news.get_news("TEST", AS_OF, days=60)
    assert items and max(i["date"] for i in items) <= AS_OF

    filings = edgar.list_filings("TEST", AS_OF)
    assert filings and max(f["filed"] for f in filings) <= AS_OF

    f = edgar.get_fundamentals("TEST", AS_OF)
    assert f["filed"] <= AS_OF and f["fiscal_year_end"] <= AS_OF
    assert f["metrics"]["revenue"] != 999.0          # the 2027 filing
    assert f["metrics"]["liabilities_to_equity"] != 99.99
