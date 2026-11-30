import pytest

from app.config import estimate_cost, get_settings


def test_settings_read_env(tmp_path):
    s = get_settings()
    assert s.app_db_path == tmp_path / "test.db"
    assert s.parley_api_key == "test-key"
    assert s.max_followup_calls == 3
    assert s.run_timeout_s == 300 and s.target_run_s == 120
    assert s.low_reliability_threshold == pytest.approx(0.30)


def test_estimate_cost_known_and_unknown_model():
    assert estimate_cost("claude-haiku-4-5", 1_000_000, 0) == pytest.approx(1.0)
    assert estimate_cost("claude-haiku-4-5", 0, 1_000_000) == pytest.approx(5.0)
    assert estimate_cost("some-unknown-model", 1000, 1000) == 0.0
