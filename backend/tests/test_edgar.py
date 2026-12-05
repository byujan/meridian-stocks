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
    assert m["revenue"] == 100.0 and m["revenue_growth_yoy"] == pytest.approx(0.25)  # vs FY2023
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


@pytest.mark.parametrize("bad", [
    "https://evil.example.com/Archives/edgar/data/123/x.htm",
    "https://www.sec.gov.evil.com/Archives/x.htm",
    "http://www.sec.gov/Archives/edgar/data/123/x.htm",
    "https://www.sec.gov/cgi-bin/browse-edgar?company=test",
])
def test_filing_text_refuses_non_sec_archive_urls(monkeypatch, bad):
    calls = []
    monkeypatch.setattr("app.data.http.sec_get_text", lambda url: calls.append(url) or "")
    with pytest.raises(ValueError, match="refusing non-SEC-archive URL"):
        edgar.get_filing_text(bad)
    assert calls == []


TOC_URL = "https://www.sec.gov/Archives/edgar/data/123/000126000003/c.htm"
TOC_HTML = (
    "<html><body><p>Table of Contents</p><p>Item 1A. Risk Factors 12</p>"
    "<p>Item 1B. Unresolved Staff Comments 20</p><p>Item 1A. Risk Factors</p>"
    "<p>Supply chain risk is material.</p></body></html>"
)


def test_filing_text_section_skips_table_of_contents(monkeypatch):
    monkeypatch.setattr("app.data.http.sec_get_text", lambda url: TOC_HTML)
    out = edgar.get_filing_text(TOC_URL, section="risk factors")
    assert out.startswith("Risk Factors Supply chain risk is material.")
    assert "Unresolved" not in out


def test_filing_text_missing_section_is_flagged():
    out = edgar.get_filing_text(TOC_URL.replace("c.htm", "missing.htm"), section="Item 9")
    assert out.startswith("[Section 'Item 9' not found")


def test_quarterly_and_trailing_twelve_months():
    f = edgar.get_fundamentals("TEST", AS_OF)
    m = f["metrics"]
    assert f["quarter_end"] == "2026-03-31" and f["ttm_end"] == "2026-03-31"
    assert m["revenue_q"] == 33.0 and m["revenue_q_yoy"] == pytest.approx(0.32)
    assert m["revenue_ttm"] == pytest.approx(128.0)  # 120 + 33 - 25; the June 10-Q is filed after AS_OF
    assert m["eps_diluted_ttm"] == pytest.approx(2.2) and m["eps_q_yoy"] == pytest.approx(0.5)
    assert m["cash"] == 45.0 and f["balance_end"] == "2026-03-31"  # latest balance sheet is the 10-Q


def test_trailing_twelve_months_before_any_10q_is_the_fiscal_year():
    f = edgar.get_fundamentals("TEST", "2026-03-01")
    assert f["metrics"]["revenue_ttm"] == 120.0 and f["ttm_end"] is None
    assert f["quarter_end"] == "2025-12-31"  # the Q4 figure inside the 10-K


def test_history_and_growth_rate():
    f = edgar.get_fundamentals("TEST", AS_OF)
    assert [h["fiscal_year_end"] for h in f["history"]] == ["2025-12-31", "2024-12-31", "2023-12-31"]
    assert f["metrics"]["revenue_cagr"] == pytest.approx((120 / 80) ** 0.5 - 1, rel=1e-3)


def test_filing_section_takes_the_body_not_the_table_of_contents():
    url = edgar.list_filings("TEST", AS_OF)[-1]["url"]
    body = edgar.get_filing_section(url, "10-K", "mdna")
    assert body.startswith("Item 7. Management") and "segment 39" in body and "Table of contents" not in body
    passages = edgar.key_passages(body, k=2)
    assert len(passages) == 2 and all(len(p) <= 2400 for p in passages)
    assert edgar.get_filing_section(url, "10-Q", "mdna") is None


def test_8k_text_starts_at_its_first_item(monkeypatch):
    from app.data import http
    monkeypatch.setattr(http, "sec_get_text", lambda url: "<p>Cover page. Commission file number.</p>"
                        "<p>Item 5.02 Departure of Directors or Certain Officers. The CFO will retire.</p>")
    url = "https://www.sec.gov/Archives/edgar/data/123/000126000009/k.htm"
    assert edgar.get_filing_text(url, form="8-K").startswith("Item 5.02 Departure")
    assert edgar.get_filing_text(url).startswith("Cover page.")
