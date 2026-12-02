import { FormEvent, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Check, Loader2 } from "lucide-react";
import { getJSON, putJSON, streamEvents, type Holding, type PortfolioRow, type PortfolioSummaryEvent, type Strategy } from "../api";
import ErrorAlert from "../components/ErrorAlert";
import PageHeader from "../components/PageHeader";
import StanceBadge from "../components/StanceBadge";
import { notifyMemosChanged, useDocumentTitle } from "../hooks/useDocumentTitle";

const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

function parseHoldings(text: string): Holding[] {
  const seen = new Set<string>();
  const out: Holding[] = [];
  for (const line of text.split(/[\n,]+/).map((s) => s.trim()).filter(Boolean)) {
    const [raw, shares] = line.split(/\s+/);
    const ticker = raw.toUpperCase();
    if (seen.has(ticker)) continue;
    seen.add(ticker);
    const n = Number(shares);
    out.push({ ticker, shares: shares && Number.isFinite(n) ? n : null });
  }
  return out;
}

const STAGE_LABEL: Record<string, string> = {
  gather: "Gathering data", sentiment: "Scoring news", analysts: "Analyst reviews",
  "analyst:news": "Analyst reviews", "analyst:fundamentals": "Analyst reviews", "analyst:strategy": "Analyst reviews",
  lead: "Lead analyst", "lead:tool": "Lead analyst", verifier: "Fact check",
};
const STAGE_PCT: Record<string, number> = { "Gathering data": 15, "Scoring news": 30, "Analyst reviews": 55, "Lead analyst": 75, "Fact check": 92 };

export default function PortfolioPage() {
  useDocumentTitle("Portfolio");
  const [text, setText] = useState("");
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [strategyId, setStrategyId] = useState("value");
  const [runTickers, setRunTickers] = useState<string[]>([]);
  const [rows, setRows] = useState<Record<string, PortfolioRow>>({});
  const [progress, setProgress] = useState<Record<string, string>>({});
  const [summary, setSummary] = useState<PortfolioSummaryEvent | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [running, setRunning] = useState(false);

  useEffect(() => {
    getJSON<{ holdings: Holding[] }>("/api/portfolio")
      .then((p) => setText(p.holdings.map((h) => (h.shares ? `${h.ticker} ${h.shares}` : h.ticker)).join("\n")))
      .catch((e) => setError(message(e)));
    getJSON<Strategy[]>("/api/strategies").then(setStrategies).catch((e) => setError(message(e)));
  }, []);

  const holdings = useMemo(() => parseHoldings(text), [text]);

  async function save() {
    setError("");
    await putJSON("/api/portfolio", { holdings });
    setSaved(true);
  }

  async function run(e: FormEvent) {
    e.preventDefault();
    if (holdings.length === 0) { setError("Add at least one holding, one ticker per line."); return; }
    setError(""); setRows({}); setProgress({}); setSummary(null); setRunning(true);
    setRunTickers(holdings.map((h) => h.ticker));
    try {
      await save();
      await streamEvents("/api/portfolio/run", { strategy_id: strategyId }, (ev) => {
        if (ev.type === "step" && ev.ticker) setProgress((p) => ({ ...p, [ev.ticker!]: STAGE_LABEL[ev.step] ?? p[ev.ticker!] ?? "Working" }));
        else if (ev.type === "portfolio_row") setRows((r) => ({ ...r, [ev.ticker]: ev }));
        else if (ev.type === "portfolio_summary") setSummary(ev);
        else if (ev.type === "error") setError(ev.message);
      });
    } catch (err) {
      setError(message(err));
    } finally {
      setRunning(false);
      notifyMemosChanged();
    }
  }

  const tableTickers = runTickers.length ? runTickers : holdings.map((h) => h.ticker);
  const results = Object.values(rows);
  const count = (s: string) => results.filter((r) => r.stance === s).length;
  const done = results.length;

  return (
    <div className="page page-wide">
      <PageHeader title="Portfolio" subtitle="Research every holding under one strategy and see which ones need a closer look." />
      <ErrorAlert error={error} />

      <div className="split">
        <form className="panel-card split-side" onSubmit={run}>
          <h2 className="card-title">Holdings</h2>
          <label className="field field-block">
            <span className="visually-hidden">Holdings</span>
            <textarea rows={8} value={text} spellCheck={false} placeholder={"AAPL 10\nMSFT 5\nKO"}
              onChange={(e) => { setText(e.target.value); setSaved(false); }} disabled={running} />
            <span className="field-help">One ticker per line. A share count after it is optional.</span>
          </label>
          <label className="field">
            <span className="field-label">Strategy</span>
            <select value={strategyId} onChange={(e) => setStrategyId(e.target.value)} disabled={running}>
              {strategies.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
          <div className="stack-actions">
            <button type="submit" className="btn btn-primary btn-block" disabled={running}>
              {running ? <><Loader2 size={16} className="spin" aria-hidden="true" /> Researching {done} of {runTickers.length}</> : holdings.length ? `Research ${holdings.length} holding${holdings.length === 1 ? "" : "s"}` : "Research holdings"}
            </button>
            <button type="button" className="btn btn-ghost btn-block" disabled={running}
              onClick={() => save().catch((e) => setError(message(e)))}>
              {saved ? <><Check size={16} aria-hidden="true" /> Holdings saved</> : "Save holdings"}
            </button>
          </div>
        </form>

        <div className="split-main">
          <dl className="kpis">
            <div><dt>Holdings</dt><dd>{tableTickers.length}</dd></div>
            <div className="kpi-bull"><dt>Bullish</dt><dd>{done ? count("Bullish") : "–"}</dd></div>
            <div className="kpi-neutral"><dt>Neutral</dt><dd>{done ? count("Neutral") : "–"}</dd></div>
            <div className="kpi-bear"><dt>Bearish</dt><dd>{done ? count("Bearish") : "–"}</dd></div>
          </dl>

          {summary && (
            <section className="summary reveal">
              <h2 className="card-title">What stands out</h2>
              <p className="prose">{summary.summary}</p>
              {summary.flagged.length > 0 && (
                <ul className="flagged">
                  {summary.flagged.map((f) => (
                    <li key={f.ticker}><AlertTriangle size={16} aria-hidden="true" /><strong>{f.ticker}</strong><span>{f.reason}</span></li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {tableTickers.length > 0 ? (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr><th scope="col">Holding</th><th scope="col">Stance</th><th scope="col" className="num">Confidence</th>
                    <th scope="col" className="num">Verified</th><th scope="col">Thesis</th></tr>
                </thead>
                <tbody>
                  {tableTickers.map((t) => {
                    const r = rows[t];
                    const stage = progress[t];
                    return (
                      <tr key={t} className={r ? "row-done" : ""}>
                        <th scope="row">{r?.memo_id ? <Link to={`/?memo=${r.memo_id}`}>{t}</Link> : t}</th>
                        <td>{r?.stance ? <StanceBadge stance={r.stance} size="sm" /> : r?.error ? <span className="cell-error">Failed</span> : <span className="muted">—</span>}</td>
                        <td className="num">{r?.confidence !== undefined ? `${Math.round(r.confidence * 100)}%` : ""}</td>
                        <td className="num">
                          {r?.faithfulness !== undefined && <>{Math.round(r.faithfulness * 100)}%{r.low_reliability && <AlertTriangle className="warn-icon" size={14} aria-label="Low reliability" />}</>}
                        </td>
                        <td>
                          {r?.error ? <span className="cell-error">{r.error}</span>
                            : r?.thesis ? <span className="cell-thesis">{r.thesis}</span>
                            : running ? (
                              <span className="row-progress">
                                <span className="row-progress-label">{stage ?? "Queued"}</span>
                                <span className="row-progress-bar"><span style={{ width: `${stage ? STAGE_PCT[stage] ?? 10 : 4}%` }} /></span>
                              </span>
                            ) : <span className="muted">Not researched yet</span>}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="panel-card empty-card">
              <h2 className="card-title">No holdings yet</h2>
              <p>Add tickers on the left, then research them together under one strategy.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
