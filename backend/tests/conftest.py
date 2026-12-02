import pytest

from app.config import get_settings


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    """Every test gets its own SQLite file and fake keys; real .env values are overridden."""
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("ALLOW_SIGNUP", "true")
    monkeypatch.setenv("PARLEY_API_KEY", "test-key")
    monkeypatch.setenv("FINNHUB_API_KEY", "test-finnhub")
    monkeypatch.setenv("FAST_MODEL", "claude-haiku-4-5")
    monkeypatch.setenv("STRONG_MODEL", "claude-sonnet-4-5")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
