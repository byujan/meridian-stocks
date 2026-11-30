import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getJSON, putJSON, streamEvents, type Holding, type PortfolioRow, type PortfolioSummaryEvent, type StepEvent, type Strategy } from "../api";
import StanceBadge from "../components/StanceBadge";

function parseHoldings(text: string): Holding[] {
  return text.split(/[\n,]+/).map((s) => s.trim()).filter(Boolean).map((line) => {
    const [ticker, shares] = line.split(/\s+/);
    return { ticker: ticker.toUpperCase(), shares: shares ? Number(shares) : null };
  });
}

export default function PortfolioPage() {
  const [text, setText] = useState("");
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [strategyId, setStrategyId] = useState("value");
  const [rows, setRows] = useState<Record<string, PortfolioRow>>({});
  const [progress, setProgress] = useState<Record<string, string>>({});
  const [summary, setSummary] = useState<PortfolioSummaryEvent | null>(null);
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);

  useEffect(() => {
    getJSON<{ holdings: Holding[] }>("/api/portfolio")
      .then((p) => setText(p.holdings.map((h) => (h.shares ? `${h.ticker} ${h.shares}` : h.ticker)).join("\n")))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
    getJSON<Strategy[]>("/api/strategies").then(setStrategies)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  async function save() {
    await putJSON("/api/portfolio", { holdings: parseHoldings(text) });
  }

  async function run(e: FormEvent) {
    e.preventDefault();
    setError(""); setRows({}); setProgress({}); setSummary(null); setRunning(true);
    try {
      await save();
      await streamEvents("/api/portfolio/run", { strategy_id: strategyId }, (ev) => {
        if (ev.type === "step" && (ev as StepEvent).ticker) setProgress((p) => ({ ...p, [ev.ticker!]: `${ev.step}: ${ev.detail}` }));
        else if (ev.type === "portfolio_row") setRows((r) => ({ ...r, [ev.ticker]: ev }));
        else if (ev.type === "portfolio_summary") setSummary(ev);
        else if (ev.type === "error") setError(ev.message);
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  }

  const tickers = parseHoldings(text).map((h) => h.ticker);
  return (
    <main>
      <h2>Portfolio</h2>
      <form onSubmit={run} className="card">
        <label className="muted">Holdings: one per line, optional share count (e.g. <code>AAPL 10</code>)</label>
        <textarea rows={6} style={{ width: "100%", marginTop: 8 }} value={text} onChange={(e) => setText(e.target.value)} />
        <div className="run-form" style={{ marginTop: 8 }}>
          <select value={strategyId} onChange={(e) => setStrategyId(e.target.value)}>
            {strategies.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <button type="button" onClick={() => save().catch((e) => setError(String(e)))}>Save holdings</button>
          <button type="submit" disabled={running}>{running ? "Researching portfolio…" : "Research all holdings"}</button>
        </div>
      </form>
      {error && <div className="banner error">{error}</div>}
      {summary && (
        <div className="card">
          <h3>Summary</h3>
          <p>{summary.summary}</p>
          {summary.flagged.length > 0 && <ul>{summary.flagged.map((f) => <li key={f.ticker}><strong>{f.ticker}</strong>: {f.reason}</li>)}</ul>}
        </div>
      )}
      <table className="grid">
        <thead><tr><th>Ticker</th><th>Stance</th><th>Confidence</th><th>Verified</th><th>Thesis / status</th></tr></thead>
        <tbody>
          {tickers.map((t) => {
            const r = rows[t];
            return (
              <tr key={t}>
                <td>{r?.memo_id ? <Link to={`/?memo=${r.memo_id}`}>{t}</Link> : t}</td>
                <td><StanceBadge stance={r?.stance} /></td>
                <td>{r?.confidence !== undefined ? `${Math.round(r.confidence * 100)}%` : ""}</td>
                <td>{r?.faithfulness !== undefined ? `${Math.round(r.faithfulness * 100)}%${r.low_reliability ? " ⚠" : ""}` : ""}</td>
                <td className={r?.error ? "rule-fail" : r ? "" : "muted"}>{r?.error ?? r?.thesis ?? progress[t] ?? (running ? "queued" : "")}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </main>
  );
}
