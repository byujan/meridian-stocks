import pytest
from fake_sources import AS_OF, install

from app.data import edgar


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    install(monkeypatch)


def test_resolve_ticker():
    assert edgar.resolve_ticker("test") == {"ticker": "TEST", "cik": 123, "name": "Test Corp"}
    assert edgar.resolve_ticker("BRK.B")["cik"] == 789
    with pytest.raises(edgar.UnknownTicker):
        edgar.resolve_ticker("ZZZZ")


def test_fundamentals_point_in_time():
    f = edgar.get_fundamentals("TEST", AS_OF)
    m = f["metrics"]
    assert f["fiscal_year_end"] == "2025-12-31" and f["filed"] == "2026-02-15"
    assert m["revenue"] == 120.0 and m["revenue_prior"] == 100.0
    assert m["revenue_growth_yoy"] == pytest.approx(0.2)
    assert m["gross_margin"] == pytest.approx(0.45) and m["gross_margin_prior"] == pytest.approx(0.40)
    assert m["operating_margin"] == pytest.approx(0.2)
    assert m["free_cash_flow"] == pytest.approx(20.0)
    assert m["liabilities_to_equity"] == pytest.approx(0.5)  # 9999 filed in 2027 is ignored
    assert m["dividends_per_share"] == 1.0 and m["dividends_per_share_prior"] == 0.8


def test_fundamentals_earlier_as_of_sees_only_older_filings():
    f = edgar.get_fundamentals("TEST", "2025-06-01")
    m = f["metrics"]
    assert f["fiscal_year_end"] == "2024-12-31"
    assert m["revenue"] == 100.0 and m["revenue_growth_yoy"] is None
    assert m["eps_diluted"] is None and m["liabilities_to_equity"] is None


def test_fundamentals_before_any_filing():
    f = edgar.get_fundamentals("TEST", "2024-01-01")
    assert f["fiscal_year_end"] is None and f["metrics"]["revenue"] is None


def test_list_filings_excludes_future():
    out = edgar.list_filings("TEST", AS_OF)
    assert [x["filed"] for x in out] == ["2026-05-20", "2026-05-01", "2026-02-15"]
    assert out[0]["url"] == "https://www.sec.gov/Archives/edgar/data/123/000126000003/c.htm"


def test_filing_text_and_section():
    url = edgar.list_filings("TEST", AS_OF)[0]["url"]
    assert edgar.get_filing_text(url).startswith("Cover page.")
    assert edgar.get_filing_text(url, section="risk factors").startswith("Risk Factors")
