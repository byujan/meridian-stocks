import math
import statistics
from datetime import date, timedelta

import pandas as pd
import yfinance as yf

from .cache import cached


def _download(ticker: str, start: date, end_exclusive: date) -> list[dict]:
    df = yf.Ticker(ticker).history(start=start.isoformat(), end=end_exclusive.isoformat(), auto_adjust=True)
    rows = []
    for idx, row in df.iterrows():
        if pd.isna(row["Close"]):
            continue
        volume = 0 if pd.isna(row["Volume"]) else int(row["Volume"])
        rows.append({"date": idx.date().isoformat(), "close": float(row["Close"]), "volume": volume})
    return rows


@cached("prices")
def get_price_history(ticker: str, as_of: str, lookback_days: int = 400) -> list[dict]:
    end = date.fromisoformat(as_of)
    rows = _download(ticker, end - timedelta(days=lookback_days), end + timedelta(days=1))
    out = [r for r in rows if r["date"] <= as_of]
    if not out:
        # Raise instead of returning []: the cache stores any return value, so an empty
        # result from a transient outage would otherwise be cached as "no price data".
        raise ValueError(f"no price data for {ticker} up to {as_of}")
    return out


def summarize_prices(rows: list[dict]) -> dict | None:
    if len(rows) < 2:
        return None
    closes = [r["close"] for r in rows]
    last = closes[-1]

    def ret(n: int) -> float | None:
        return last / closes[-1 - n] - 1 if len(closes) > n else None

    def ma(n: int) -> float | None:
        return sum(closes[-n:]) / n if len(closes) >= n else None

    window = closes[-253:]
    daily = [b / a - 1 for a, b in zip(window, window[1:])]
    high = max(closes[-252:])
    return {
        "as_of_date": rows[-1]["date"],
        "last_close": last,
        "return_1m": ret(21),
        "return_3m": ret(63),
        "return_6m": ret(126),
        "return_12m": ret(252),
        "ma_50": ma(50),
        "ma_200": ma(200),
        "high_52w": high,
        "pct_below_52w_high": 1 - last / high,
        "volatility_annual": statistics.pstdev(daily) * math.sqrt(252) if len(daily) > 1 else None,
    }
