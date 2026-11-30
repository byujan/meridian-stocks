# Demo checklist (video + Demo Day)

Before recording:
- [ ] `uv run pytest -q` passes; backend and frontend running.
- [ ] Pre-run the demo memos so "Past memos" opens them instantly: AAPL (Value), NVDA (Momentum), KO (Dividend), plus one low-reliability example (look in eval results for one).
- [ ] Portfolio holds AAPL, MSFT, KO, NVDA, and a portfolio run was completed today.

Script (≤ 2 min):
1. Problem (15 s): pros have analysts and terminals; individuals have headlines and chatbots that make things up.
2. Live run (45 s): research MSFT under Growth. Narrate the trace: three analysts in parallel, the lead opens an 8-K, the verifier checks claims.
3. Memo (30 s): stance, % of claims verified, click a citation to show the source, strategy checklist.
4. Portfolio (15 s): table plus flagged holdings.
5. Does it work (15 s): one slide of eval numbers, including where it fails.

Failure fallbacks: if Parley is slow, open a cached memo from "Past memos" instead of running live.
