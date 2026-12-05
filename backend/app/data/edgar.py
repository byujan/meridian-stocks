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
    "capex": [("PaymentsToAcquirePropertyPlantAndEquipment", "USD"), ("PaymentsToAcquireProductiveAssets", "USD")],
    "dividends_per_share": [("CommonStockDividendsPerShareDeclared", "USD/shares"),
                            ("CommonStockDividendsPerShareCashPaid", "USD/shares")],
    "liabilities": [("Liabilities", "USD")],
    "equity": [("StockholdersEquity", "USD")],
    "cash": [("CashAndCashEquivalentsAtCarryingValue", "USD")],
    "long_term_debt": [("LongTermDebtNoncurrent", "USD"), ("LongTermDebt", "USD")],
}
INSTANT = {"liabilities", "equity", "cash", "long_term_debt"}
FORMS = ("10-K", "10-Q")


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


@cached("edgar_facts_v3")
def _facts(cik: int) -> dict[str, list[dict]]:
    """Only the concepts we use, from 10-K and 10-Q filings, tagged with concept preference rank."""
    gaap = http.sec_get_json(FACTS_URL.format(cik=cik)).get("facts", {}).get("us-gaap", {})
    out: dict[str, list[dict]] = {}
    for metric, candidates in CONCEPTS.items():
        rows = []
        for rank, (concept, unit) in enumerate(candidates):
            for e in gaap.get(concept, {}).get("units", {}).get(unit, []):
                form = e.get("form", "")
                if form.startswith(FORMS) and "filed" in e and "end" in e:
                    rows.append({"start": e.get("start"), "end": e["end"], "val": float(e["val"]),
                                 "filed": e["filed"], "rank": rank, "form": form[:4]})
        out[metric] = rows
    return out


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _annual_by_end(entries: list[dict], as_of: str) -> dict[str, dict]:
    """Full-year values known on as_of: one per fiscal-year end, preferring the best concept,
    then the most recent filing on or before as_of (restatements count only once filed)."""
    ok = [e for e in entries if e["filed"] <= as_of and e.get("form", "10-K") == "10-K" and e.get("start")
          and 330 <= _days(e["start"], e["end"]) <= 400]
    by_end: dict[str, dict] = {}
    for e in sorted(ok, key=lambda e: (e["rank"], -date.fromisoformat(e["filed"]).toordinal())):
        by_end.setdefault(e["end"], e)
    return by_end


def _year_before(iso: str) -> str:
    d = date.fromisoformat(iso)
    return (d.replace(day=28) if d.month == 2 and d.day == 29 else d).replace(year=d.year - 1).isoformat()


def _period(entries: list[dict], as_of: str, end: str, length: int, tol: int = 10) -> dict | None:
    """The best-ranked, most recently filed value for a period of about `length` days ending near `end`."""
    ok = [e for e in entries if e["filed"] <= as_of and e.get("start") and abs(_days(e["end"], end)) <= tol
          and abs(_days(e["start"], e["end"]) - length) <= tol]
    return min(ok, key=lambda e: (e["rank"], -date.fromisoformat(e["filed"]).toordinal()), default=None)


def _ttm(entries: list[dict], as_of: str, fy: dict | None) -> dict | None:
    """Trailing twelve months = last fiscal year + year-to-date since then - the same span a year earlier.
    Returns {"val", "end", "filed"}; just the fiscal year when no 10-Q has been filed since."""
    if not fy:
        return None
    fy_end = fy["end"]
    ytd = [e for e in entries if e["filed"] <= as_of and e.get("start") and e["end"] > fy_end
           and abs(_days(fy_end, e["start"]) - 1) <= 7 and _days(e["start"], e["end"]) >= 80]
    if not ytd:
        return {"val": fy["val"], "end": fy_end, "filed": fy["filed"]}
    cur = max(ytd, key=lambda e: (e["end"], -e["rank"], e["filed"]))
    span = _days(cur["start"], cur["end"])
    prior = _period(entries, as_of, _year_before(cur["end"]), span)
    if prior is None:
        return None
    return {"val": fy["val"] + cur["val"] - prior["val"], "end": cur["end"], "filed": max(cur["filed"], fy["filed"])}


def _q4(entries: list[dict], as_of: str, fy: dict | None) -> dict | None:
    """A fourth quarter is never filed on its own: it is the fiscal year minus the nine months to Q3."""
    if not fy or not fy.get("start"):
        return None
    nine = [e for e in entries if e["filed"] <= as_of and e.get("start") and e["end"] < fy["end"]
            and abs(_days(fy["start"], e["start"])) <= 7 and 255 <= _days(e["start"], e["end"]) <= 290]
    if not nine:
        return None
    y = max(nine, key=lambda e: (e["end"], -e["rank"], e["filed"]))
    start = date.fromordinal(date.fromisoformat(y["end"]).toordinal() + 1).isoformat()
    return {"start": start, "end": fy["end"], "val": fy["val"] - y["val"], "filed": fy["filed"],
            "rank": fy["rank"], "form": "10-K"}


def _latest_quarter(entries: list[dict], as_of: str, annual: dict[str, dict]) -> tuple[dict | None, dict | None]:
    """The most recent three-month value and the same quarter a year earlier. When the latest filing is a
    10-K, that quarter is derived as Q4."""
    q = [e for e in entries if e["filed"] <= as_of and e.get("start") and 80 <= _days(e["start"], e["end"]) <= 100]
    cur = max(q, key=lambda e: (e["end"], -e["rank"], e["filed"])) if q else None
    fy = annual[max(annual)] if annual else None
    if fy and (cur is None or fy["end"] > cur["end"]):
        derived = _q4(entries, as_of, fy)
        if derived:
            prior_fy = next((r for end, r in annual.items() if abs(_days(end, _year_before(fy["end"]))) <= 10), None)
            prior = _period(entries, as_of, _year_before(fy["end"]), _days(derived["start"], derived["end"])) \
                or _q4(entries, as_of, prior_fy)
            return derived, prior
    if cur is None:
        return None, None
    return cur, _period(entries, as_of, _year_before(cur["end"]), _days(cur["start"], cur["end"]))


def _latest_instant(entries: list[dict], as_of: str) -> float | None:
    ok = [e for e in entries if e["filed"] <= as_of]
    if not ok:
        return None
    return max(ok, key=lambda e: (e["end"], -e["rank"], e["filed"]))["val"]


def _latest_instant_row(entries: list[dict], as_of: str) -> dict | None:
    ok = [e for e in entries if e["filed"] <= as_of]
    return max(ok, key=lambda e: (e["end"], -e["rank"], e["filed"])) if ok else None


def _ratio(a: float | None, b: float | None) -> float | None:
    return a / b if a is not None and b not in (None, 0) else None


def _growth(a: float | None, b: float | None) -> float | None:
    r = _ratio(a, b)
    return r - 1 if r is not None and b and b > 0 else None


@cached("fundamentals_v4")
def get_fundamentals(ticker: str, as_of: str) -> dict:
    info = resolve_ticker(ticker)
    facts = _facts(info["cik"])
    ann = {k: _annual_by_end(facts.get(k, []), as_of) for k in CONCEPTS if k not in INSTANT}
    ends = sorted(ann["revenue"] or ann["net_income"], reverse=True)
    cur = ends[0] if ends else None
    prior = next((e for e in ends[1:] if 330 <= _days(e, cur) <= 400), None) if cur else None

    def v(metric: str, end: str | None) -> float | None:
        return ann[metric].get(end, {}).get("val") if end else None

    def ttm(metric: str) -> dict | None:
        return _ttm(facts.get(metric, []), as_of, ann[metric].get(cur)) if cur else None

    rev, rev_prior = v("revenue", cur), v("revenue", prior)
    ocf, capex = v("operating_cash_flow", cur), v("capex", cur)
    src = (ann["revenue"].get(cur) or ann["net_income"].get(cur)) if cur else None

    t = {k: ttm(k) for k in ("revenue", "net_income", "eps_diluted", "operating_income", "operating_cash_flow", "capex")}
    tv = {k: (x["val"] if x else None) for k, x in t.items()}
    ttm_rows = [x for x in t.values() if x]
    ttm_end = max((x["end"] for x in ttm_rows), default=None)
    # TTM figures are only comparable when they cover the same twelve months.
    if ttm_end:
        tv = {k: (x["val"] if x and x["end"] == ttm_end else None) for k, x in t.items()}

    q_rev, q_rev_prior = _latest_quarter(facts.get("revenue", []), as_of, ann["revenue"])
    q_eps, q_eps_prior = _latest_quarter(facts.get("eps_diluted", []), as_of, ann["eps_diluted"])
    q_gp, _ = _latest_quarter(facts.get("gross_profit", []), as_of, ann["gross_profit"])
    if q_gp and q_rev and q_gp["end"] != q_rev["end"]:
        q_gp = None
    if q_eps and q_rev and q_eps["end"] != q_rev["end"]:
        q_eps = q_eps_prior = None

    bal = {k: _latest_instant_row(facts.get(k, []), as_of) for k in INSTANT}
    bv = {k: (r["val"] if r else None) for k, r in bal.items()}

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
        "liabilities_to_equity": _ratio(bv["liabilities"], bv["equity"]),
        "dividends_per_share": v("dividends_per_share", cur),
        "dividends_per_share_prior": v("dividends_per_share", prior),
        # Trailing twelve months, using 10-Qs filed since the last 10-K.
        "revenue_ttm": tv["revenue"],
        "net_income_ttm": tv["net_income"],
        "eps_diluted_ttm": tv["eps_diluted"],
        "operating_margin_ttm": _ratio(tv["operating_income"], tv["revenue"]),
        "free_cash_flow_ttm": tv["operating_cash_flow"] - tv["capex"]
        if tv["operating_cash_flow"] is not None and tv["capex"] is not None else None,
        # Latest reported quarter versus the same quarter a year earlier.
        "revenue_q": q_rev["val"] if q_rev else None,
        "revenue_q_yoy": _growth(q_rev and q_rev["val"], q_rev_prior and q_rev_prior["val"]),
        "gross_margin_q": _ratio(q_gp and q_gp["val"], q_rev and q_rev["val"]),
        "eps_diluted_q": q_eps["val"] if q_eps else None,
        "eps_q_yoy": _growth(q_eps and q_eps["val"], q_eps_prior and q_eps_prior["val"]),
        # Latest balance sheet (10-K or 10-Q).
        "cash": bv["cash"],
        "long_term_debt": bv["long_term_debt"],
    }

    history = []
    for end in ends[:5]:
        r, oi = v("revenue", end), v("operating_income", end)
        o, c = v("operating_cash_flow", end), v("capex", end)
        history.append({"fiscal_year_end": end, "revenue": r, "net_income": v("net_income", end),
                        "gross_margin": _ratio(v("gross_profit", end), r), "operating_margin": _ratio(oi, r),
                        "filed": ann["revenue"].get(end, ann["net_income"].get(end, {})).get("filed"), "eps_diluted": v("eps_diluted", end),
                        "free_cash_flow": o - c if o is not None and c is not None else None})
    revs = [(h["fiscal_year_end"], h["revenue"]) for h in history if h["revenue"]]
    if len(revs) >= 3 and revs[-1][1] > 0:
        years = _days(revs[-1][0], revs[0][0]) / 365.25
        metrics["revenue_cagr"] = (revs[0][1] / revs[-1][1]) ** (1 / years) - 1
        metrics["revenue_cagr_years"] = round(years)

    bal_row = max((r for r in bal.values() if r), key=lambda r: r["end"], default=None)
    return {
        "ticker": info["ticker"], "company": info["name"], "cik": info["cik"], "as_of": as_of,
        "fiscal_year_end": cur, "filed": src["filed"] if src else None, "metrics": metrics,
        "ttm_end": ttm_end if ttm_end and ttm_end != cur else None,
        "ttm_filed": max((x["filed"] for x in ttm_rows), default=None),
        "quarter_end": q_rev["end"] if q_rev else None, "quarter_filed": q_rev["filed"] if q_rev else None,
        "quarter_form": q_rev.get("form") if q_rev else None,
        "balance_end": bal_row["end"] if bal_row else None, "balance_filed": bal_row["filed"] if bal_row else None,
        "balance_form": bal_row.get("form") if bal_row else None,
        "history": history,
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


@cached("filing_full_text")
def _full_text(url: str) -> str:
    if not url.startswith(SEC_ARCHIVE_PREFIX):
        raise ValueError(f"refusing non-SEC-archive URL: {url}")
    text = BeautifulSoup(http.sec_get_text(url), "html.parser").get_text(" ")
    return re.sub(r"\s+", " ", text).strip()


_8K_ITEM = re.compile(r"item\s+\d\.\d{2}\b", re.I)


def get_filing_text(url: str, section: str | None = None, max_chars: int = 15000, form: str | None = None) -> str:
    text = _full_text(url)
    if form == "8-K" and not section:
        # An 8-K opens with pages of cover and XBRL boilerplate; the news starts at its first item, e.g. "Item 5.02".
        m = _8K_ITEM.search(text)
        if m:
            text = text[m.start():]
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


_SEP = r"\s*[.:\-\u2013\u2014]?\s*"
_MGMT = r"management[\u2019'`]?s?\s+discussion"
# (start heading, end heading). End headings include the item's title so cross-references such as
# "see Part II, Item 8 of this Form 10-K" don't cut a section short.
SECTIONS: dict[tuple[str, str], tuple[str, str]] = {
    ("10-K", "mdna"): (rf"item\s*7{_SEP}{_MGMT}", rf"item\s*7a{_SEP}quantitative|item\s*8{_SEP}financial\s+statements"),
    ("10-K", "risk"): (rf"item\s*1a{_SEP}risk\s+factors",
                       rf"item\s*1b{_SEP}unresolved|item\s*1c{_SEP}cybersecurity|item\s*2{_SEP}properties"),
    ("10-Q", "mdna"): (rf"item\s*2{_SEP}{_MGMT}", rf"item\s*3{_SEP}quantitative|item\s*4{_SEP}controls"),
}


def get_filing_section(url: str, form: str, section: str) -> str | None:
    """The body of a standard 10-K/10-Q item, e.g. MD&A or Risk Factors, or None if it can't be found.
    Headings also appear in the table of contents and in cross-references, so the longest span between
    a start heading and the next end heading is taken as the body."""
    start_re, end_re = SECTIONS[(form, section)]
    text = _full_text(url)
    best = ""
    for m in re.finditer(start_re, text, re.I):
        end = re.compile(end_re, re.I).search(text, m.end())
        body = text[m.start(): end.start() if end else len(text)]
        if len(body) > len(best):
            best = body
    return best if len(best) > 500 else None


_TOPIC = re.compile(r"revenue|sales|margin|demand|growth|outlook|expect|guidance|competition|liquidity|segment|"
                    r"tariff|regulat|pricing|customers|supply", re.I)
_CHANGE = re.compile(r"increase|decrease|grew|grow|declin|rose|fell|driven by|due to|compared|offset|higher|lower", re.I)


def _substance(passage: str) -> int:
    """Explanatory sentences score: ones that name a business topic and a change. Tables of numbers,
    which have few real sentences, score low."""
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", passage) if len(x) > 40 and sum(c.isalpha() for c in x) > len(x) * 0.6]
    return sum(2 if _CHANGE.search(x) and _TOPIC.search(x) else 1 if _TOPIC.search(x) else 0 for x in sentences)


def key_passages(text: str, k: int = 4, size: int = 1200) -> list[str]:
    """Split a long section into ~size-char passages at sentence ends and keep the k most substantive
    (most figures and business terms), in document order."""
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)
    passages, cur = [], ""
    for sent in sentences:
        if cur and len(cur) + len(sent) > size:
            passages.append(cur)
            cur = ""
        cur = f"{cur} {sent}".strip() if cur else sent[: size * 2]
    if cur:
        passages.append(cur)
    passages = passages[1:] or passages  # the first passage is mostly the heading and boilerplate
    ranked = sorted(range(len(passages)), key=lambda i: -_substance(passages[i]))[:k]
    return [passages[i] for i in sorted(ranked)]
