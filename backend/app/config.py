from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    anthropic_api_key: str = ""  # direct Anthropic API; takes priority over Parley when set
    parley_api_key: str = ""
    parley_base_url: str = "https://parley.api.mit.edu"
    finnhub_api_key: str = ""
    sec_user_agent: str = "InvestmentResearchAgent student-project contact@example.com"
    fast_model: str = "claude-haiku-5-5"
    strong_model: str = "claude-sonnet-4-6"  # Sonnet 5.5 rejects forced tool_choice, which the pipeline uses
    app_db_path: Path = BACKEND_DIR / "app.db"
    max_followup_calls: int = 3
    run_timeout_s: int = 300
    target_run_s: int = 120
    low_reliability_threshold: float = 0.30
    allow_signup: bool = True  # set ALLOW_SIGNUP=false once your accounts exist; the first account can always be created
    session_days: int = 7
    cookie_secure: bool = False  # set true when served over HTTPS


@lru_cache
def get_settings() -> Settings:
    return Settings()


# USD per million tokens (input, output). Public list prices, used only as a cost proxy:
# Parley is free to students, but the impact analysis reports what a run would cost at list price.
MODEL_PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-haiku-4-5": (1.0, 5.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-sonnet-4-5": (3.0, 15.0),
    "claude-opus-4-8": (5.0, 25.0),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = MODEL_PRICES.get(model, (0.0, 0.0))
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000
