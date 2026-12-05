"""Kalshi prediction-market odds, read from its public market-data API (no account, read-only).

Two kinds of markets are useful to an equity memo:
- macro: the next Fed decision, inflation, GDP and recession odds, which set the backdrop for any stock;
- company: markets on the company itself, such as its next reported EPS or revenue, a CEO change or a lawsuit.

Prices are only available live, so markets are used only when the memo's as-of date is today. A backtest
with a past as-of date gets none, which keeps future information out of historical memos.
"""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from . import http
from .cache import cached

BASE = "https://api.elections.kalshi.com/trade-api/v2"
MACRO = [  # (series, label, events to include)
    ("KXFEDDECISION", "Next Fed rate decision", 1),
    ("KXCPIYOY", "Inflation (CPI, year over year)", 1),
    ("KXGDP", "US real GDP growth", 1),
    ("KXRECSSNBER", "US recession", 2),
]
SKIP_SERIES = re.compile(r"EARNINGSMENTION|MENTION|PRICEINCREASE|JOIN", re.I)
NAME_SUFFIXES = re.compile(r"\b(inc|corp|corporation|co|company|ltd|plc|holdings?|group|the|class [a-z]|/[a-z]+/?)\b\.?", re.I)
MAX_COMPANY_EVENTS = 4
MIN_VOLUME = 500  # contracts traded; thinner markets say little


def is_live(as_of: str) -> bool:
    """Market prices are current, so they only belong in a memo dated today (or yesterday, across time zones)."""
    return date.fromisoformat(as_of) >= datetime.now(timezone.utc).date() - timedelta(days=1)


def _get(path: str, **params):
    return http.kalshi_get_json(f"{BASE}{path}", params=params)


@cached("kalshi_company_series")
def _company_series(day: str) -> list[dict]:
    """All series in Kalshi's Companies category (about 1,500), refreshed daily."""
    return [{"ticker": s["ticker"], "title": s["title"]} for s in _get("/series", category="Companies").get("series", [])]


def _short_name(company: str) -> str:
    name = NAME_SUFFIXES.sub(" ", company.replace(",", " "))
    return re.sub(r"\s+", " ", name).strip()


def company_series(ticker: str, company: str, day: str) -> list[dict]:
    """Series about this company, best first: its EPS and revenue markets, then other markets naming it."""
    t = ticker.upper().replace("-", "")
    variants = {t, t.rstrip("L"), t + "L"} if t.startswith("GOOG") else {t}
    name = _short_name(company)
    first = name.split(" ")[0] if name else ""
    name_re = re.compile(rf"\b{re.escape(first)}\b", re.I) if len(first) >= 3 else None
    picked: list[tuple[int, dict]] = []
    for s in _company_series(day):
        if SKIP_SERIES.search(s["ticker"]):
            continue
        st = s["ticker"].upper()
        if any(st in (f"KX{v}EPS", f"KX{v}REV") for v in variants):
            picked.append((0, s))
        elif any(st in (f"KX{v}", f"KX{v}A") for v in variants):
            picked.append((1, s))
        elif name_re and name_re.search(s["title"]):
            picked.append((2, s))
    return [s for _, s in sorted(picked, key=lambda p: (p[0], p[1]["ticker"]))]


def _prob(m: dict) -> float | None:
    """Implied probability of Yes: the bid/ask midpoint when the spread is tight, else the last trade."""
    f = lambda k: float(m[k]) if m.get(k) not in (None, "") else None  # noqa: E731
    bid, ask, last = f("yes_bid_dollars"), f("yes_ask_dollars"), f("last_price_dollars")
    if bid and ask and 0 <= ask - bid <= 0.10:
        return round((bid + ask) / 2, 3)
    return last


def _volume(m: dict) -> float:
    try:
        return float(m.get("volume_fp") or 0)
    except ValueError:
        return 0.0


def _summarize(event: dict) -> dict | None:
    """One event as {title, closes, volume, outcomes: [(label, prob)]}. Ladders of "Above X" markets are
    reduced to the thresholds either side of 50%, which is where the market's central estimate sits."""
    markets = [m for m in event.get("markets", []) if m.get("status") in ("active", "open") and _prob(m) is not None]
    volume = sum(_volume(m) for m in markets)
    if not markets or volume < MIN_VOLUME:
        return None
    outcomes = [(m.get("yes_sub_title") or m.get("subtitle") or m["ticker"], _prob(m)) for m in markets]
    ladder = all(re.match(r"(above|at least|over|more than|>)", o[0], re.I) for o in outcomes) and len(outcomes) > 3
    if ladder:
        def level(label: str) -> float:
            n = re.search(r"-?\d+(\.\d+)?", label.replace(",", ""))
            return float(n.group()) if n else 0.0
        outcomes.sort(key=lambda o: level(o[0]))
        cross = next((i for i, o in enumerate(outcomes) if o[1] < 0.5), len(outcomes))
        outcomes = outcomes[max(0, cross - 2): cross + 2]
    else:
        outcomes = sorted(outcomes, key=lambda o: -o[1])[:5]
    closes = min(m["close_time"] for m in markets)[:10]
    return {"event": event["event_ticker"], "series": event.get("series_ticker") or event["event_ticker"].split("-")[0],
            "title": event["title"], "sub_title": event.get("sub_title") or "",
            "closes": closes, "volume": round(volume), "ladder": ladder,
            "outcomes": [{"label": label, "prob": p} for label, p in outcomes]}


def _open_events(series: str, limit: int) -> list[dict]:
    try:
        events = _get("/events", series_ticker=series, status="open", with_nested_markets="true", limit=10).get("events", [])
    except Exception:  # one unavailable series shouldn't drop the rest
        return []
    out = []
    for e in sorted(events, key=lambda e: min((m["close_time"] for m in e.get("markets", [])), default="9999")):
        if (s := _summarize(e)) is not None:
            out.append(s)
        if len(out) >= limit:
            break
    return out


@cached("kalshi_markets_v2")
def get_market_context(ticker: str, company: str, as_of: str, hour: str) -> dict:
    """Macro and company markets for a memo dated as_of. `hour` (UTC, e.g. 2026-12-05T15) is part of the cache
    key so prices are refreshed hourly. Returns {"as_of_time", "macro": [...], "company": [...]}."""
    if not is_live(as_of):
        return {"as_of_time": None, "macro": [], "company": []}

    def macro(job):
        series, label, n = job
        return [{**e, "topic": label} for e in _open_events(series, n)]

    candidates = company_series(ticker, company, as_of)[:8]
    with ThreadPoolExecutor(max_workers=3) as pool:
        macro_events = [e for group in pool.map(macro, MACRO) for e in group]
        company_events = [e for group in pool.map(lambda s: _open_events(s["ticker"], 1), candidates) for e in group]
    return {"as_of_time": f"{hour}:00Z", "macro": macro_events, "company": company_events[:MAX_COMPANY_EVENTS]}


def describe(e: dict, as_of_time: str) -> str:
    """Evidence text for one event, in words the analysts and the fact-checker can cite."""
    odds = "; ".join(f"{o['label']}: {o['prob'] * 100:.0f}%" for o in e["outcomes"])
    ladder = " These are cumulative thresholds, so the market's central estimate lies where the odds cross 50%." \
        if e["ladder"] else ""
    return (f"Kalshi prediction market \"{e['title']}\"{' (' + e['sub_title'] + ')' if e['sub_title'] else ''}, "
            f"closing {e['closes']}. Implied probabilities at {as_of_time}: {odds}.{ladder} "
            f"{e['volume']:,} contracts traded. Prices reflect traders' bets, not a forecast by Meridian.")
