from ..evidence import EvidenceStore
from ..llm import LLM, Trace
from .schemas import Memo, Verification

SYSTEM = """You are a strict fact-checker. For each numbered claim, decide whether the evidence shown with it
supports the claim.
- supported: the evidence states or directly implies the claim (numbers must match after rounding).
- partially: part of the claim is supported but part is missing, overstated, or not in the evidence.
- unsupported: the evidence does not support the claim, contradicts it, or no evidence is cited.
Judge ONLY against the evidence shown, never your own knowledge. Return one verdict per claim index."""


def verify(llm: LLM, memo: Memo, evidence: EvidenceStore, *, model: str, trace: Trace, threshold: float) -> dict:
    if not memo.claims:
        return {"verdicts": [], "faithfulness": 0.0, "unsupported_rate": 1.0, "low_reliability": True}

    cited_by_claim = [[evidence.get(eid) for eid in c.evidence_ids if evidence.has(eid)] for c in memo.claims]

    blocks = []
    for i, claim in enumerate(memo.claims):
        cited = cited_by_claim[i]
        ev_text = "\n".join(f"  [{e.id}] {e.content[:1500]}" for e in cited) or "  (no evidence cited)"
        blocks.append(f"Claim {i}: {claim.text}\nEvidence:\n{ev_text}")

    result = llm.structured(step="verifier", model=model, system=SYSTEM, user="\n\n".join(blocks),
                            schema=Verification, trace=trace)
    by_index = {v.index: v for v in result.verdicts}
    n_claims = len(memo.claims)
    if set(by_index) == set(range(1, n_claims + 1)):  # model numbered the claims from 1; the prompt starts at 0
        by_index = {k - 1: v for k, v in by_index.items()}

    verdicts = []
    for i, claim in enumerate(memo.claims):
        v = by_index.get(i)
        if not cited_by_claim[i]:
            verdict, reason = "unsupported", "No evidence cited."
        elif v is None:
            verdict, reason = "unsupported", "No verdict returned by verifier."
        else:
            verdict, reason = v.verdict, v.reason
        verdicts.append({"index": i, "text": claim.text, "evidence_ids": claim.evidence_ids,
                         "verdict": verdict, "reason": reason})

    n = len(verdicts)
    supported = sum(v["verdict"] == "supported" for v in verdicts)
    unsupported = sum(v["verdict"] == "unsupported" for v in verdicts)
    return {"verdicts": verdicts, "faithfulness": round(supported / n, 3),
            "unsupported_rate": round(unsupported / n, 3), "low_reliability": unsupported / n > threshold}
