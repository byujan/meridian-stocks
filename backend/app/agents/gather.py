from dataclasses import dataclass, field

from ..data import edgar, news, prices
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


METRIC_LABELS = {
    "revenue": ("Revenue", _money),
    "revenue_growth_yoy": ("Revenue growth year over year", _pct),
    "gross_margin": ("Gross margin", _pct),
    "gross_margin_prior": ("Gross margin, prior fiscal year", _pct),
    "operating_margin": ("Operating margin", _pct),
    "net_income": ("Net income", _money),
    "eps_diluted": ("Diluted EPS", _num),
    "free_cash_flow": ("Free cash flow (operating cash flow minus capex)", _money),
    "liabilities_to_equity": ("Total liabilities to shareholders' equity", _num),
    "dividends_per_share": ("Dividends per share", _num),
    "dividends_per_share_prior": ("Dividends per share, prior fiscal year", _num),
    "pe_ratio": ("P/E ratio (last close / diluted EPS)", _num),
    "dividend_yield": ("Dividend yield (dividends per share / last close)", _pct),
}


def format_fundamentals(f: dict) -> list[tuple[str, str]]:
    src = f"fiscal year ending {f['fiscal_year_end']}, 10-K filed {f['filed']}"
    lines = []
    for key, (label, fmt) in METRIC_LABELS.items():
        value = f["metrics"].get(key)
        if value is not None:
            lines.append((key, f"{label}: {fmt(value)} ({src})"))
    return lines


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
        m = g.fundamentals["metrics"]
        if g.price_summary:
            last = g.price_summary["last_close"]
            eps, dps = m.get("eps_diluted"), m.get("dividends_per_share")
            m["pe_ratio"] = last / eps if eps and eps > 0 else None
            m["dividend_yield"] = dps / last if dps else None
        for key, line in format_fundamentals(g.fundamentals):
            evidence.add(Evidence(id=f"fund:{key}", kind="fundamental", title=line.split(":")[0],
                                  content=line, date=g.fundamentals["filed"]))

    try:
        items = news.get_news(g.ticker, as_of)
        for i, item in enumerate(items):
            evidence.add(Evidence(id=f"news:{i}", kind="news", title=item["headline"],
                                  content=item["summary"] or item["headline"], date=item["date"], url=item["url"]))
        if not items:
            g.gaps.append("news (no articles in the last 30 days)")
    except Exception as exc:
        g.gaps.append(f"news ({type(exc).__name__}: {exc})")

    try:
        for f in edgar.list_filings(g.ticker, as_of):
            eid = evidence.add(Evidence(
                id=f"filing:{f['form']}-{f['filed']}", kind="filing", title=f"Form {f['form']} filed {f['filed']}",
                content=f"Form {f['form']} filed {f['filed']}. Text not read yet (lead analyst can open it).",
                date=f["filed"], url=f["url"]))
            g.filings[eid] = f["url"]
    except Exception as exc:
        g.gaps.append(f"filings ({type(exc).__name__})")

    return g
