import { FormEvent, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { getJSON, streamEvents, type MemoRecord, type MemoSummary, type StepEvent, type Strategy } from "../api";
import MemoView from "../components/MemoView";
import StanceBadge from "../components/StanceBadge";
import TraceLog from "../components/TraceLog";

export default function ResearchPage() {
  const [params, setParams] = useSearchParams();
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [ticker, setTicker] = useState("AAPL");
  const [strategyId, setStrategyId] = useState("value");
  const [asOf, setAsOf] = useState("");
  const [steps, setSteps] = useState<StepEvent[]>([]);
  const [record, setRecord] = useState<MemoRecord | null>(null);
  const [history, setHistory] = useState<MemoSummary[]>([]);
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);

  const refreshHistory = () => getJSON<MemoSummary[]>("/api/memos").then(setHistory).catch(() => undefined);

  useEffect(() => {
    getJSON<Strategy[]>("/api/strategies").then(setStrategies).catch((e) => setError(e instanceof Error ? e.message : String(e)));
    refreshHistory();
  }, []);

  useEffect(() => {
    const id = params.get("memo");
    if (id && id !== record?.id) {
      getJSON<MemoRecord>(`/api/memos/${id}`).then((r) => { setRecord(r); setSteps([]); }).catch((e) => setError(e instanceof Error ? e.message : String(e)));
    }
  }, [params]); // eslint-disable-line react-hooks/exhaustive-deps

  async function run(e: FormEvent) {
    e.preventDefault();
    setRunning(true); setSteps([]); setRecord(null); setError("");
    let ended = false;   // saw a memo or an error event
    try {
      await streamEvents("/api/research", { ticker, strategy_id: strategyId, as_of: asOf || null }, (ev) => {
        if (ev.type === "step") setSteps((s) => [...s, ev]);
        else if (ev.type === "memo") { ended = true; setRecord(ev.record); setParams({ memo: ev.memo_id }, { replace: true }); }
        else if (ev.type === "error") { ended = true; setError(ev.message); }
      });
      if (!ended) setError("Run ended unexpectedly — check the backend logs.");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
      refreshHistory();
    }
  }

  return (
    <div className="layout">
      <aside className="sidebar">
        <h3>Past memos</h3>
        <ul className="history">
          {history.map((h) => (
            <li key={h.id}>
              <button onClick={() => setParams({ memo: h.id })} className={h.id === record?.id ? "active" : ""}>
                <strong>{h.ticker}</strong> <StanceBadge stance={h.stance} />
                <span className="muted"> {h.strategy_id} · {h.as_of}</span>
              </button>
            </li>
          ))}
        </ul>
      </aside>
      <main>
        <form className="run-form" onSubmit={run}>
          <input value={ticker} onChange={(e) => setTicker(e.target.value.toUpperCase())} placeholder="Ticker" required />
          <select value={strategyId} onChange={(e) => setStrategyId(e.target.value)}>
            {strategies.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} title="Optional: research as of a past date" />
          <button type="submit" disabled={running}>{running ? "Researching…" : "Research"}</button>
        </form>
        {error && <div className="banner error">{error}</div>}
        <TraceLog steps={steps} />
        {record && <MemoView record={record} />}
      </main>
    </div>
  );
}
