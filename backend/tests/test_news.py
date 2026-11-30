import pytest
from fake_sources import AS_OF, install

from app.config import get_settings
from app.data import news


def test_news_filters_future_and_dedupes(monkeypatch):
    install(monkeypatch)
    items = news.get_news("TEST", AS_OF)
    assert [i["headline"] for i in items] == ["Test Corp beats estimates", "Test Corp names new CFO"]
    assert items[0]["date"] == "2026-06-10" and items[0]["url"] == "https://example.com/1"


def test_news_sends_token_in_header_not_url(monkeypatch):
    seen = {}

    def fake_get_json(url, params=None, headers=None):
        seen.update(url=url, params=params, headers=headers)
        return []

    from app.data import http
    monkeypatch.setattr(http, "get_json", fake_get_json)
    news.get_news("TEST", AS_OF, days=7)
    assert seen["headers"]["X-Finnhub-Token"] == "test-finnhub"
    assert "token" not in seen["params"] and seen["params"]["from"] == "2026-06-08"


def test_news_without_key_raises(monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(news.NewsUnavailable):
        news.get_news("TEST", AS_OF)
