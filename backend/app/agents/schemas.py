from typing import Literal

from pydantic import BaseModel, Field, field_validator

Stance = Literal["Bullish", "Neutral", "Bearish"]


class Claim(BaseModel):
    text: str = Field(description="One factual or analytical statement.")
    evidence_ids: list[str] = Field(description="IDs of the evidence items supporting it, e.g. ['news:3', 'fund:revenue'].")


class RuleCheck(BaseModel):
    rule: str
    result: Literal["pass", "fail", "unknown"]
    evidence_ids: list[str] = Field(default_factory=list)


class AnalystReport(BaseModel):
    summary: str = Field(description="3-6 sentence assessment.")
    claims: list[Claim]
    signal: int = Field(description="-2 strongly negative, -1 negative, 0 neutral/mixed, 1 positive, 2 strongly positive.")
    insufficient_data: bool = False
    rules: list[RuleCheck] = Field(default_factory=list, description="Strategy-fit analyst only: one entry per rule.")

    @field_validator("signal")
    @classmethod
    def _clamp(cls, v: int) -> int:
        return max(-2, min(2, v))


class Memo(BaseModel):
    stance: Stance
    confidence: float = Field(description="0-1: strength and agreement of the evidence.")
    thesis: str = Field(description="2-4 sentence core view.")
    bull_case: str
    bear_case: str
    risks: list[str]
    strategy_fit_summary: str
    claims: list[Claim] = Field(description="6-12 claims covering every factual statement in the memo.")

    @field_validator("confidence")
    @classmethod
    def _clamp(cls, v: float) -> float:
        return max(0.0, min(1.0, v))


class ClaimVerdict(BaseModel):
    index: int
    verdict: Literal["supported", "partially", "unsupported"]
    reason: str


class Verification(BaseModel):
    verdicts: list[ClaimVerdict]


class SentimentItem(BaseModel):
    id: str
    score: float = Field(description="-1 clearly negative for shareholders … +1 clearly positive.")
    relevance: float = Field(description="0 not about this company … 1 directly about it.")
    reason: str

    @field_validator("score")
    @classmethod
    def _clamp_score(cls, v: float) -> float:
        return max(-1.0, min(1.0, v))

    @field_validator("relevance")
    @classmethod
    def _clamp_rel(cls, v: float) -> float:
        return max(0.0, min(1.0, v))


class SentimentBatch(BaseModel):
    items: list[SentimentItem]


class FlaggedHolding(BaseModel):
    ticker: str
    reason: str


class PortfolioSummary(BaseModel):
    summary: str
    flagged: list[FlaggedHolding]
