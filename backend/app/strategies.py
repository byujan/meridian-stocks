from . import store

# Plain-English rules. Thresholds are deliberately simple proxies (see spec §4).
PRESETS = [
    {"id": "value", "name": "Value", "description": "Solid businesses priced below what they are worth.",
     "rules": ["P/E ratio below 20 (proxy for the market median)",
               "Positive free cash flow in the latest fiscal year",
               "Total liabilities-to-equity below 1.5 (proxy for debt/equity below 1)",
               "Price more than 15% below its 52-week high"]},
    {"id": "growth", "name": "Growth", "description": "Companies growing revenue quickly with improving economics.",
     "rules": ["Revenue growth year over year above 15%",
               "Gross margin higher than the prior fiscal year",
               "News sentiment positive on balance (relevance-weighted mean above 0)"]},
    {"id": "momentum", "name": "Momentum", "description": "Stocks already in a strong uptrend.",
     "rules": ["Price above its 200-day moving average",
               "6-month return above SPY's 6-month return",
               "News sentiment trend not negative"]},
    {"id": "dividend", "name": "Dividend", "description": "Reliable, well-covered income.",
     "rules": ["Dividend yield above 2.5%",
               "Diluted EPS exceeds dividends per share (payout covered by earnings)",
               "Dividends per share not cut versus the prior fiscal year"]},
]


def _ensure_seeded() -> None:
    if not store.list_strategy_rows():
        for preset in PRESETS:
            store.upsert_strategy(preset)


def list_strategies() -> list[dict]:
    _ensure_seeded()
    return store.list_strategy_rows()


def get_strategy(sid: str) -> dict | None:
    _ensure_seeded()
    return store.get_strategy_row(sid)


def update_strategy(sid: str, rules: list[str], description: str | None = None) -> dict | None:
    s = get_strategy(sid)
    if s is None:
        return None
    s["rules"] = [r.strip() for r in rules if r.strip()]
    if description is not None:
        s["description"] = description
    store.upsert_strategy(s)
    return s
