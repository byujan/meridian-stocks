from fakes import FakeLLM

from app.agents.schemas import Claim, ClaimVerdict, Memo, Verification
from app.agents.verifier import verify
from app.evidence import Evidence, EvidenceStore
from app.llm import Trace


def _memo(claims):
    return Memo(stance="Neutral", confidence=0.5, thesis="t", bull_case="b", bear_case="r", risks=[],
                strategy_fit_summary="s", claims=claims)


def _evidence():
    ev = EvidenceStore()
    ev.add(Evidence(id="fund:revenue", kind="fundamental", title="Revenue", content="Revenue: $120.00"))
    return ev


def test_verify_scores_and_flags():
    claims = [Claim(text="Revenue was $120.", evidence_ids=["fund:revenue"]),
              Claim(text="Revenue was $500.", evidence_ids=["fund:revenue"]),
              Claim(text="No source.", evidence_ids=[])]
    llm = FakeLLM({"Verification": lambda u: Verification(verdicts=[
        ClaimVerdict(index=0, verdict="supported", reason="matches"),
        ClaimVerdict(index=1, verdict="unsupported", reason="wrong number"),
        ClaimVerdict(index=2, verdict="supported", reason="model was lenient")])})
    out = verify(llm, _memo(claims), _evidence(), model="strong", trace=Trace(), threshold=0.30)
    assert [v["verdict"] for v in out["verdicts"]] == ["supported", "unsupported", "unsupported"]
    assert out["faithfulness"] == round(1 / 3, 3) and out["unsupported_rate"] == round(2 / 3, 3)
    assert out["low_reliability"] is True
    prompt = llm.calls[0]["user"]
    assert "Claim 0: Revenue was $120." in prompt and "[fund:revenue] Revenue: $120.00" in prompt
    assert "(no evidence cited)" in prompt


def test_missing_verdict_defaults_to_unsupported():
    llm = FakeLLM({"Verification": lambda u: Verification(verdicts=[])})
    out = verify(llm, _memo([Claim(text="x", evidence_ids=["fund:revenue"])]), _evidence(),
                 model="strong", trace=Trace(), threshold=0.30)
    assert out["verdicts"][0]["verdict"] == "unsupported" and "No verdict" in out["verdicts"][0]["reason"]


def test_all_supported_is_reliable():
    llm = FakeLLM({"Verification": lambda u: Verification(verdicts=[ClaimVerdict(index=0, verdict="supported", reason="")])})
    out = verify(llm, _memo([Claim(text="x", evidence_ids=["fund:revenue"])]), _evidence(),
                 model="strong", trace=Trace(), threshold=0.30)
    assert out["faithfulness"] == 1.0 and out["low_reliability"] is False


def test_no_claims_is_low_reliability():
    out = verify(FakeLLM({}), _memo([]), _evidence(), model="strong", trace=Trace(), threshold=0.30)
    assert out == {"verdicts": [], "faithfulness": 0.0, "unsupported_rate": 1.0, "low_reliability": True}


def test_hallucinated_evidence_ids_are_unsupported():
    llm = FakeLLM({"Verification": lambda u: Verification(verdicts=[ClaimVerdict(index=0, verdict="supported", reason="lenient")])})
    out = verify(llm, _memo([Claim(text="x", evidence_ids=["bogus:1"])]), _evidence(),
                 model="strong", trace=Trace(), threshold=0.30)
    assert out["verdicts"][0]["verdict"] == "unsupported"
    assert out["verdicts"][0]["reason"] == "No evidence cited."


def test_one_based_verdict_indices_are_shifted():
    claims = [Claim(text="a", evidence_ids=["fund:revenue"]), Claim(text="b", evidence_ids=["fund:revenue"])]
    llm = FakeLLM({"Verification": lambda u: Verification(verdicts=[
        ClaimVerdict(index=1, verdict="supported", reason="first"),
        ClaimVerdict(index=2, verdict="unsupported", reason="second")])})
    out = verify(llm, _memo(claims), _evidence(), model="strong", trace=Trace(), threshold=0.30)
    assert [(v["verdict"], v["reason"]) for v in out["verdicts"]] == [("supported", "first"), ("unsupported", "second")]


def test_strategy_rules_are_given_to_the_verifier():
    llm = FakeLLM({"Verification": lambda u: Verification(verdicts=[ClaimVerdict(index=0, verdict="supported", reason="")])})
    verify(llm, _memo([Claim(text="P/E is above the 20x limit.", evidence_ids=["fund:revenue"])]), _evidence(),
           model="strong", trace=Trace(), threshold=0.30, rules=["P/E ratio below 20"])
    assert "Strategy rules the memo is graded against:\n- P/E ratio below 20" in llm.calls[0]["user"]
