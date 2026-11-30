import pytest
from fakes import FakeLLM, sentiment_responder

from app.agents.schemas import SentimentItem
from app.agents.sentiment import score_texts, sentiment_trend, weighted_mean
from app.evidence import Evidence
from app.llm import Trace


def test_score_texts_batches_and_keeps_only_requested_ids():
    llm = FakeLLM({"SentimentBatch": sentiment_responder})
    items = [(f"news:{i}", f"headline {i}") for i in range(25)]
    out = score_texts(llm, items, model="fast", trace=Trace(), subject="Test Corp (TEST)")
    assert len(llm.calls) == 2 and set(out) == {f"news:{i}" for i in range(25)}
    assert "Test Corp (TEST)" in llm.calls[0]["user"] and "[news:0] headline 0" in llm.calls[0]["user"]


def test_trend_and_weighted_mean():
    news = [Evidence(id="a", kind="news", title="t", content="c", date="2026-06-01"),
            Evidence(id="b", kind="news", title="t", content="c", date="2026-06-01"),
            Evidence(id="c", kind="news", title="t", content="c", date="2026-06-02")]
    scores = {"a": SentimentItem(id="a", score=1.0, relevance=1.0, reason=""),
              "b": SentimentItem(id="b", score=0.0, relevance=1.0, reason=""),
              "c": SentimentItem(id="c", score=-1.0, relevance=0.1, reason="")}  # low relevance: not in trend
    assert sentiment_trend(news, scores) == [{"date": "2026-06-01", "score": 0.5, "n": 2}]
    assert weighted_mean(scores) == pytest.approx((1.0 + 0.0 - 0.1) / 2.1, abs=1e-3)
    assert weighted_mean({}) is None


def test_scores_are_clamped():
    assert SentimentItem(id="x", score=3, relevance=-1, reason="").model_dump() == \
        {"id": "x", "score": 1.0, "relevance": 0.0, "reason": ""}
