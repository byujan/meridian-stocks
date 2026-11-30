from datetime import date, datetime, timedelta, timezone

from ..config import get_settings
from . import http
from .cache import cached

FINNHUB_URL = "https://finnhub.io/api/v1/company-news"


class NewsUnavailable(RuntimeError):
    pass


@cached("news")
def get_news(ticker: str, as_of: str, days: int = 30, limit: int = 40) -> list[dict]:
    key = get_settings().finnhub_api_key
    if not key:
        raise NewsUnavailable("FINNHUB_API_KEY is not set in backend/.env")
    start = date.fromisoformat(as_of) - timedelta(days=days)
    raw = http.get_json(
        FINNHUB_URL,
        params={"symbol": ticker, "from": start.isoformat(), "to": as_of},
        headers={"X-Finnhub-Token": key},
    )
    items, seen = [], set()
    for a in raw or []:
        day = datetime.fromtimestamp(a["datetime"], tz=timezone.utc).date().isoformat()
        headline = (a.get("headline") or "").strip()
        if day > as_of or not headline or headline.lower() in seen:
            continue
        seen.add(headline.lower())
        items.append({
            "date": day, "headline": headline, "summary": (a.get("summary") or "")[:600],
            "source": a.get("source", ""), "url": a.get("url", ""),
        })
    items.sort(key=lambda i: i["date"], reverse=True)
    return items[:limit]
