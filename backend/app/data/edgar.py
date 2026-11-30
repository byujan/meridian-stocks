import re
from datetime import date

from bs4 import BeautifulSoup

from . import http
from .cache import cached

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}"
SEC_ARCHIVE_PREFIX = "https://www.sec.gov/Archives/"

# metric -> candidate (us-gaap concept, unit) in preference order. Companies switch concepts over time.
CONCEPTS: dict[str, list[tuple[str, str]]] = {
    "revenue": [("Revenues", "USD"), ("RevenueFromContractWithCustomerExcludingAssessedTax", "USD"),
                ("SalesRevenueNet", "USD")],
    "gross_profit": [("GrossProfit", "USD")],
    "operating_income": [("OperatingIncomeLoss", "USD")],
    "net_income": [("NetIncomeLoss", "USD")],
    "eps_diluted": [("EarningsPerShareDiluted", "USD/shares")],
    "operating_cash_flow": [("NetCashProvidedByUsedInOperatingActivities", "USD")],
    "capex": [("PaymentsToAcquirePropertyPlantAndEquipment", "USD")],
    "dividends_per_share": [("CommonStockDividendsPerShareDeclared", "USD/shares"),
                            ("CommonStockDividendsPerShareCashPaid", "USD/shares")],
    "liabilities": [("Liabilities", "USD")],
    "equity": [("StockholdersEquity", "USD")],
}
INSTANT = {"liabilities", "equity"}


class UnknownTicker(ValueError):
    pass


@cached("edgar_tickers")
def _ticker_map() -> dict:
    raw = http.sec_get_json(TICKERS_URL)
    return {v["ticker"].upper(): {"cik": int(v["cik_str"]), "name": v["title"]} for v in raw.values()}


def resolve_ticker(ticker: str) -> dict:
    t = ticker.strip().upper().replace(".", "-")
    info = _ticker_map().get(t)
    if not info:
        raise UnknownTicker(f"Unknown ticker '{ticker}' (not found in SEC company list)")
    return {"ticker": t, "cik": info["cik"], "name": info["name"]}


@cached("edgar_facts")
def _facts(cik: int) -> dict[str, list[dict]]:
    """Only the concepts we use, only from 10-K filings, tagged with concept preference rank."""
    gaap = http.sec_get_json(FACTS_URL.format(cik=cik)).get("facts", {}).get("us-gaap", {})
    out: dict[str, list[dict]] = {}
    for metric, candidates in CONCEPTS.items():
        rows = []
        for rank, (concept, unit) in enumerate(candidates):
            for e in gaap.get(concept, {}).get("units", {}).get(unit, []):
                if e.get("form", "").startswith("10-K") and "filed" in e and "end" in e:
                    rows.append({"start": e.get("start"), "end": e["end"], "val": float(e["val"]),
                                 "filed": e["filed"], "rank": rank})
        out[metric] = rows
    return out


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _annual_by_end(entries: list[dict], as_of: str) -> dict[str, dict]:
    """Full-year values known on as_of: one per fiscal-year end, preferring the best concept,
    then the most recent filing on or before as_of (restatements count only once filed)."""
    ok = [e for e in entries if e["filed"] <= as_of and e.get("start") and 330 <= _days(e["start"], e["end"]) <= 400]
    by_end: dict[str, dict] = {}
    for e in sorted(ok, key=lambda e: (e["rank"], -date.fromisoformat(e["filed"]).toordinal())):
        by_end.setdefault(e["end"], e)
    return by_end


def _latest_instant(entries: list[dict], as_of: str) -> float | None:
    ok = [e for e in entries if e["filed"] <= as_of]
    if not ok:
        return None
    return max(ok, key=lambda e: (e["end"], -e["rank"], e["filed"]))["val"]


def _ratio(a: float | None, b: float | None) -> float | None:
    return a / b if a is not None and b not in (None, 0) else None


@cached("fundamentals")
def get_fundamentals(ticker: str, as_of: str) -> dict:
    info = resolve_ticker(ticker)
    facts = _facts(info["cik"])
    ann = {k: _annual_by_end(facts.get(k, []), as_of) for k in CONCEPTS if k not in INSTANT}
    ends = sorted(ann["revenue"] or ann["net_income"], reverse=True)
    cur = ends[0] if ends else None
    prior = next((e for e in ends[1:] if 330 <= _days(e, cur) <= 400), None) if cur else None

    def v(metric: str, end: str | None) -> float | None:
        return ann[metric].get(end, {}).get("val") if end else None

    rev, rev_prior = v("revenue", cur), v("revenue", prior)
    ocf, capex = v("operating_cash_flow", cur), v("capex", cur)
    src = (ann["revenue"].get(cur) or ann["net_income"].get(cur)) if cur else None
    metrics = {
        "revenue": rev,
        "revenue_prior": rev_prior,
        "revenue_growth_yoy": _ratio(rev, rev_prior) - 1 if _ratio(rev, rev_prior) is not None else None,
        "gross_margin": _ratio(v("gross_profit", cur), rev),
        "gross_margin_prior": _ratio(v("gross_profit", prior), rev_prior),
        "operating_margin": _ratio(v("operating_income", cur), rev),
        "net_income": v("net_income", cur),
        "eps_diluted": v("eps_diluted", cur),
        "free_cash_flow": ocf - capex if ocf is not None and capex is not None else None,
        "liabilities_to_equity": _ratio(
            _latest_instant(facts.get("liabilities", []), as_of), _latest_instant(facts.get("equity", []), as_of)
        ),
        "dividends_per_share": v("dividends_per_share", cur),
        "dividends_per_share_prior": v("dividends_per_share", prior),
    }
    return {
        "ticker": info["ticker"], "company": info["name"], "cik": info["cik"], "as_of": as_of,
        "fiscal_year_end": cur, "filed": src["filed"] if src else None, "metrics": metrics,
    }


@cached("filings")
def list_filings(ticker: str, as_of: str, forms: tuple = ("10-K", "10-Q", "8-K"), limit: int = 10) -> list[dict]:
    info = resolve_ticker(ticker)
    recent = http.sec_get_json(SUBMISSIONS_URL.format(cik=info["cik"]))["filings"]["recent"]
    out = []
    for acc, filed, form, doc in zip(
        recent["accessionNumber"], recent["filingDate"], recent["form"], recent["primaryDocument"]
    ):
        if form in forms and filed <= as_of:
            out.append({"accession": acc, "form": form, "filed": filed,
                        "url": ARCHIVE_URL.format(cik=info["cik"], acc=acc.replace("-", ""), doc=doc)})
        if len(out) >= limit:
            break
    return out


@cached("filing_text")
def get_filing_text(url: str, section: str | None = None, max_chars: int = 15000) -> str:
    if not url.startswith(SEC_ARCHIVE_PREFIX):
        raise ValueError(f"refusing non-SEC-archive URL: {url}")
    text = BeautifulSoup(http.sec_get_text(url), "html.parser").get_text(" ")
    text = re.sub(r"\s+", " ", text).strip()
    if section:
        needle, lower = section.lower(), text.lower()
        hits, pos = [], lower.find(needle)
        while pos >= 0:
            hits.append(pos)
            pos = lower.find(needle, pos + 1)
        if not hits:
            return (f"[Section '{section}' not found; showing document start] " + text)[:max_chars]
        # The first match is usually the table of contents; the body heading is the second.
        text = text[hits[1] if len(hits) >= 2 else hits[0]:]
    return text[:max_chars]
