import threading
import time

import httpx

from ..config import get_settings

_sec_lock = threading.Lock()
_sec_last = 0.0


def get_json(url: str, params: dict | None = None, headers: dict | None = None):
    r = httpx.get(url, params=params, headers=headers, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.json()


def get_text(url: str, headers: dict | None = None) -> str:
    r = httpx.get(url, headers=headers, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.text


def _sec_headers() -> dict:
    return {"User-Agent": get_settings().sec_user_agent, "Accept-Encoding": "gzip, deflate"}


def _sec_throttle() -> None:
    """SEC allows 10 requests/second; stay under it across threads."""
    global _sec_last
    with _sec_lock:
        wait = 0.12 - (time.monotonic() - _sec_last)
        if wait > 0:
            time.sleep(wait)
        _sec_last = time.monotonic()


def sec_get_json(url: str):
    _sec_throttle()
    return get_json(url, headers=_sec_headers())


def sec_get_text(url: str) -> str:
    _sec_throttle()
    return get_text(url, headers=_sec_headers())


_kalshi_lock = threading.Lock()
_kalshi_last = 0.0


def kalshi_get_json(url: str, params: dict | None = None):
    """Kalshi's public API allows a handful of requests a second: space them out and back off on 429."""
    global _kalshi_last
    for attempt in range(4):
        with _kalshi_lock:
            wait = 0.15 - (time.monotonic() - _kalshi_last)
            if wait > 0:
                time.sleep(wait)
            _kalshi_last = time.monotonic()
        try:
            return get_json(url, params=params)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 429 or attempt == 3:
                raise
            time.sleep(1.0 * (attempt + 1))
