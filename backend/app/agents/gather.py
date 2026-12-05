from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from dataclasses import dataclass, field

from ..data import edgar, kalshi, news, prices
from ..evidence import Evidence, EvidenceStore


@dataclass
class GatherResult:
    ticker: str
    company: str
    cik: int
    as_of: str
    prices: list[dict] = field(default_factory=list)
    price_summary: dict | None = None
    spy_summary: dict | None = None
    fundamentals: dict | None = None
    filings: dict[str, str] = field(default_factory=dict)
    gaps: list[str] = field(default_factory=list)
    markets: dict | None = None  # Kalshi odds, live memos only (see data/kalshi.py)


def _pct(x):
    return "n/a" if x is None else f"{x * 100:.1f}%"


def _num(x):
    return "n/a" if x is None else f"{x:.2f}"


def _money(x):
    if x is None:
        return "n/a"
    for unit, div in (("T", 1e12), ("B", 1e9), ("M", 1e6)):
        if abs(x) >= div:
            return f"${x / div:.2f}{unit}"
    return f"${x:,.2f}"


# metric -> (label, formatter, basis). The basis says which filing period the figure comes from.
METRIC_LABELS = {
    "revenue": ("Revenue", _money, "annual"),
    "revenue_growth_yoy": ("Revenue growth year over year", _pct, "annual"),
    "gross_margin": ("Gross margin", _pct, "annual"),
    "gross_margin_prior": ("Gross margin, prior fiscal year", _pct, "annual"),
    "operating_margin": ("Operating margin", _pct, "annual"),
    "net_income": ("Net income", _money, "annual"),
    "eps_diluted": ("Diluted EPS", _num, "annual"),
    "free_cash_flow": ("Free cash flow (operating cash flow minus capex)", _money, "annual"),
    "dividends_per_share": ("Dividends per share", _num, "annual"),
    "dividends_per_share_prior": ("Dividends per share, prior fiscal year", _num, "annual"),
    "revenue_cagr": ("Revenue compound annual growth", _pct, "history"),
    "revenue_ttm": ("Revenue, trailing twelve months", _money, "ttm"),
    "net_income_ttm": ("Net income, trailing twelve months", _money, "ttm"),
    "eps_diluted_ttm": ("Diluted EPS, trailing twelve months", _num, "ttm"),
    "operating_margin_ttm": ("Operating margin, trailing twelve months", _pct, "ttm"),
    "free_cash_flow_ttm": ("Free cash flow, trailing twelve months", _money, "ttm"),
    "revenue_q": ("Revenue, latest quarter", _money, "quarter"),
    "revenue_q_yoy": ("Revenue growth, latest quarter vs the same quarter a year earlier", _pct, "quarter"),
    "gross_margin_q": ("Gross margin, latest quarter", _pct, "quarter"),
    "eps_diluted_q": ("Diluted EPS, latest quarter", _num, "quarter"),
    "eps_q_yoy": ("Diluted EPS growth, latest quarter vs the same quarter a year earlier", _pct, "quarter"),
    "liabilities_to_equity": ("Total liabilities to shareholders' equity", _num, "balance"),
    "cash": ("Cash and cash equivalents", _money, "balance"),
    "long_term_debt": ("Long-term debt", _money, "balance"),
    "pe_ratio": ("P/E ratio", _num, "price"),
    "dividend_yield": ("Dividend yield (dividends per share / last close)", _pct, "annual"),
}


def _basis(f: dict, basis: str) -> tuple[str, str | None]:
    """(source description, date) for a metric's basis."""
    annual = f"fiscal year ending {f['fiscal_year_end']}, 10-K filed {f['filed']}"
    if basis == "ttm" and f.get("ttm_end"):
        return f"12 months ending {f['ttm_end']}: last 10-K plus 10-Q year-to-date, filed through {f['ttm_filed']}", f["ttm_filed"]
    if basis == "quarter" and f.get("quarter_end") and f.get("quarter_form") == "10-K":
        return (f"fourth quarter ending {f['quarter_end']}, derived from the 10-K filed {f['quarter_filed']} "
                f"(full year minus the first nine months)"), f["quarter_filed"]
    if basis == "quarter" and f.get("quarter_end"):
        return f"quarter ending {f['quarter_end']}, {f.get('quarter_form') or 'filing'} filed {f['quarter_filed']}", f["quarter_filed"]
    if basis == "balance" and f.get("balance_end"):
        return f"balance sheet at {f['balance_end']}, {f.get('balance_form') or 'filing'} filed {f['balance_filed']}", f["balance_filed"]
    if basis == "history":
        return f"{f['metrics'].get('revenue_cagr_years')} fiscal years through {f['fiscal_year_end']}, 10-K filings", f["filed"]
    if basis == "price":
        eps = "trailing-twelve-month" if f.get("pe_basis") == "ttm" else "latest fiscal year"
        return f"last close / {eps} diluted EPS; {_basis(f, f.get('pe_basis') or 'annual')[0]}", f["filed"]
    return annual, f["filed"]


def format_fundamentals(f: dict) -> list[tuple[str, str, str | None]]:
    """(metric key, evidence line, date) for each available metric."""
    lines = []
    for key, (label, fmt, basis) in METRIC_LABELS.items():
        value = f["metrics"].get(key)
        if value is not None:
            src, when = _basis(f, basis)
            lines.append((key, f"{label}: {fmt(value)} ({src})", when))
    return lines


def format_history(f: dict) -> str | None:
    rows = [h for h in f.get("history", []) if h.get("revenue") is not None]
    if len(rows) < 2:
        return None
    lines = [f"Fiscal year ending {h['fiscal_year_end']}: revenue {_money(h['revenue'])}, net income "
             f"{_money(h['net_income'])}, operating margin {_pct(h['operating_margin'])}, diluted EPS "
             f"{_num(h['eps_diluted'])}, free cash flow {_money(h['free_cash_flow'])}" for h in rows]
    return "Annual results from 10-K filings, newest first. " + "; ".join(lines) + "."


SECTION_TITLES = {"mdna": "Management's discussion and analysis", "risk": "Risk factors"}


def _price_text(s: dict, label: str) -> str:
    return (
        f"{label} as of {s['as_of_date']}: last close {s['last_close']:.2f}; returns 1m {_pct(s['return_1m'])}, "
        f"3m {_pct(s['return_3m'])}, 6m {_pct(s['return_6m'])}, 12m {_pct(s['return_12m'])}; "
        f"50-day average {_num(s['ma_50'])}, 200-day average {_num(s['ma_200'])}; 52-week high "
        f"{s['high_52w']:.2f} ({_pct(s['pct_below_52w_high'])} below it); annualized volatility "
        f"{_pct(s['volatility_annual'])}."
    )


def gather(ticker: str, as_of: str, evidence: EvidenceStore) -> GatherResult:
    info = edgar.resolve_ticker(ticker)  # UnknownTicker propagates
    g = GatherResult(ticker=info["ticker"], company=info["name"], cik=info["cik"], as_of=as_of)

    try:
        g.prices = prices.get_price_history(g.ticker, as_of)
        g.price_summary = prices.summarize_prices(g.prices)
        if g.price_summary is None:
            g.gaps.append("prices (no data)")
    except Exception as exc:
        g.gaps.append(f"prices ({type(exc).__name__})")
    if g.price_summary:
        evidence.add(Evidence(id="price:summary", kind="price", title=f"{g.ticker} price summary",
                              content=_price_text(g.price_summary, g.ticker), date=g.price_summary["as_of_date"]))

    try:
        g.spy_summary = prices.summarize_prices(prices.get_price_history("SPY", as_of))
        if g.spy_summary:
            evidence.add(Evidence(id="price:spy", kind="price", title="SPY (S&P 500 ETF) price summary",
                                  content=_price_text(g.spy_summary, "SPY"), date=g.spy_summary["as_of_date"]))
        else:
            g.gaps.append("benchmark SPY (unavailable)")
    except Exception:
        g.gaps.append("benchmark SPY (unavailable)")  # the momentum rule needs SPY, so this caps confidence

    try:
        g.fundamentals = edgar.get_fundamentals(g.ticker, as_of)
        if not g.fundamentals.get("fiscal_year_end"):
            g.gaps.append("fundamentals (no annual 10-K data filed before as-of date)")
    except Exception as exc:
        g.gaps.append(f"fundamentals ({type(exc).__name__})")
    if g.fundamentals and g.fundamentals.get("fiscal_year_end"):
        f, m = g.fundamentals, g.fundamentals["metrics"]
        if g.price_summary:
            last = g.price_summary["last_close"]
            dps = m.get("dividends_per_share")
            # Prefer trailing-twelve-month EPS, the convention for a quoted P/E, when 10-Qs are newer than the 10-K.
            eps, f["pe_basis"] = (m["eps_diluted_ttm"], "ttm") if m.get("eps_diluted_ttm") and f.get("ttm_end") \
                else (m.get("eps_diluted"), "annual")
            m["pe_ratio"] = last / eps if eps and eps > 0 else None
            m["dividend_yield"] = dps / last if dps else None
        for key, line, when in format_fundamentals(f):
            evidence.add(Evidence(id=f"fund:{key}", kind="fundamental", title=line.split(":")[0],
                                  content=line, date=when))
        if hist := format_history(f):
            evidence.add(Evidence(id="fund:history", kind="fundamental", title="Five-year annual results",
                                  content=hist, date=f["filed"]))

    try:
        items = news.get_news(g.ticker, as_of)
        for i, item in enumerate(items):
            evidence.add(Evidence(id=f"news:{i}", kind="news", title=item["headline"],
                                  content=item["summary"] or item["headline"], date=item["date"], url=item["url"]))
        if not items:
            g.gaps.append("news (no articles in the last 30 days)")
    except Exception as exc:
        g.gaps.append(f"news ({type(exc).__name__}: {exc})")

    _add_markets(g, as_of, evidence)

    try:
        listed = edgar.list_filings(g.ticker, as_of)
        for f in listed:
            eid = evidence.add(Evidence(
                id=f"filing:{f['form']}-{f['filed']}", kind="filing", title=f"Form {f['form']} filed {f['filed']}",
                content=f"Form {f['form']} filed {f['filed']}. Text not read yet (lead analyst can open it).",
                date=f["filed"], url=f["url"]))
            g.filings[eid] = f["url"]
    except Exception as exc:
        listed = []
        g.gaps.append(f"filings ({type(exc).__name__})")
    _add_filing_sections(g, listed, evidence)

    return g


def _add_markets(g: GatherResult, as_of: str, evidence: EvidenceStore) -> None:
    """Prediction-market odds as evidence. Optional context: a memo dated in the past, or Kalshi being
    unreachable, leaves them out without counting as a data gap (gaps cap the memo's confidence)."""
    if not kalshi.is_live(as_of):
        g.markets = {"note": "Prediction-market odds are only available for memos dated today.", "macro": [], "company": []}
        return
    try:
        hour = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
        ctx = kalshi.get_market_context(g.ticker, g.company, as_of, hour)
        items = [(e, Evidence(id=f"market:{e['event'].lower()}", kind="market", title=e["title"], date=as_of,
                              content=kalshi.describe(e, ctx["as_of_time"]),
                              url=f"https://kalshi.com/markets/{e['series'].lower()}"))
                 for group in ("macro", "company") for e in ctx[group]]
    except Exception as exc:  # market odds are optional context; never fail the memo over them
        g.markets = {"note": f"Kalshi was unavailable ({type(exc).__name__}).", "macro": [], "company": []}
        return
    for e, ev in items:
        e["evidence_id"] = evidence.add(ev)
    g.markets = ctx


def _add_filing_sections(g: GatherResult, listed: list[dict], evidence: EvidenceStore) -> None:
    """Key passages from the MD&A and Risk Factors of the latest 10-K and the MD&A of the latest 10-Q:
    what analysts read for management's own account of results and outlook."""
    latest = {form: next((f for f in listed if f["form"] == form), None) for form in ("10-K", "10-Q")}
    if latest["10-Q"] and latest["10-K"] and latest["10-Q"]["filed"] < latest["10-K"]["filed"]:
        latest["10-Q"] = None  # the 10-K already covers that period
    jobs = [(f, form, sec) for form, f in latest.items() if f for sec in (("mdna", "risk") if form == "10-K" else ("mdna",))]

    def fetch(job):
        f, form, sec = job
        try:
            return job, edgar.get_filing_section(f["url"], form, sec)
        except Exception:
            return job, None

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(fetch, jobs))
    for (f, form, sec), text in results:
        base = f"filing:{form}-{f['filed']}"
        if not text:  # unusual layouts; the lead analyst can still open the filing itself
            continue
        for i, passage in enumerate(edgar.key_passages(text, k=4 if sec == "mdna" else 3), 1):
            evidence.add(Evidence(id=f"{base}:{sec}:{i}", kind="filing", url=f["url"], date=f["filed"],
                                  title=f"{SECTION_TITLES[sec]}, {form} filed {f['filed']}, excerpt {i}",
                                  content=passage))
    return g
