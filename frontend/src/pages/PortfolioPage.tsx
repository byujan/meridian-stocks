import { FormEvent, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AlertTriangle, Check, Loader2 } from "lucide-react";
import { getJSON, putJSON, type Holding, type PortfolioResult, type PortfolioRow, type PortfolioRunSummary, type PortfolioSummaryEvent, type Strategy } from "../api";
import StanceMix from "../components/StanceMix";
import { tickerList } from "../hooks/useRecent";
import ErrorAlert from "../components/ErrorAlert";
import PageHeader from "../components/PageHeader";
import StanceBadge from "../components/StanceBadge";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { stagesByTicker, startRun, useRuns } from "../runs";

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

const STAGE_PCT: Record<string, number> = { "Gathering data": 15, "Scoring news": 30, "Analyst reviews": 55, "Lead analyst": 75, "Fact check": 92 };
const when = (iso: string) => new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

export default function PortfolioPage() {
  useDocumentTitle("Portfolio");
  const [text, setText] = useState("");
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [strategyId, setStrategyId] = useState("value");
  const [params, setParams] = useSearchParams();
  const runParam = params.get("run");
  const [stored, setStored] = useState<PortfolioResult | null>(null);
  const [history, setHistory] = useState<PortfolioRunSummary[]>([]);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [starting, setStarting] = useState(false);
  // A run in progress (or just finished) comes from the run store, so it survives leaving the page.
  // Otherwise show the review named in the address, or the latest one saved on the server.
  const latestLive = useRuns().find((r) => r.kind === "portfolio");
  const running = starting || latestLive?.status === "running";
  const live = latestLive && (!runParam || latestLive.id === runParam) ? latestLive : undefined;

  const loadHistory = () => getJSON<PortfolioRunSummary[]>("/api/portfolio/runs").then(setHistory).catch(() => {});
  useEffect(() => {
    getJSON<{ holdings: Holding[] }>("/api/portfolio")
      .then((p) => setText(p.holdings.map((h) => (h.shares ? `${h.ticker} ${h.shares}` : h.ticker)).join("\n")))
      .catch((e) => setError(message(e)));
    getJSON<Strategy[]>("/api/strategies").then(setStrategies).catch((e) => setError(message(e)));
  }, []);
  useEffect(() => {
    loadHistory();
    const path = runParam ? `/api/portfolio/runs/${runParam}` : "/api/portfolio/last";
    getJSON<PortfolioResult | null>(path).then(setStored).catch((e) => { setStored(null); setError(message(e)); });
  }, [runParam, latestLive?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  const shown = live ?? stored;
  const shownId = live?.id ?? stored?.run_id;
  const shownStrategy = live?.params.strategy_id ?? stored?.strategy_id;
  useEffect(() => { if (shownStrategy) setStrategyId(shownStrategy); }, [shownId]); // eslint-disable-line react-hooks/exhaustive-deps
  const runTickers = live ? live.params.tickers ?? [] : stored?.tickers ?? [];
  const rows: Record<string, PortfolioRow> = Object.fromEntries(
    (live ? live.events.filter((e): e is PortfolioRow => e.type === "portfolio_row") : stored?.rows ?? []).map((r) => [r.ticker, r]));
  const progress = live ? stagesByTicker(live.events) : {};
  const summary: PortfolioSummaryEvent | null = live
    ? (live.events.find((e) => e.type === "portfolio_summary") as PortfolioSummaryEvent | undefined) ?? null
    : stored?.summary ?? null;
  const runError = live?.error ?? (live?.events.find((e) => e.type === "error" && !e.ticker) as { message: string } | undefined)?.message;
  const shownRunning = live?.status === "running";
  const liveDone = latestLive?.events.filter((e) => e.type === "portfolio_row").length ?? 0;

  const holdings = useMemo(() => parseHoldings(text), [text]);

  async function save() {
    setError("");
    await putJSON("/api/portfolio", { holdings });
    setSaved(true);
  }

  async function run(e: FormEvent) {
    e.preventDefault();
    if (holdings.length === 0) { setError("Add at least one holding, one ticker per line."); return; }
    setError(""); setStarting(true);
    try {
      await save();
      const tickers = holdings.map((h) => h.ticker);
      setParams({}, { replace: true });
      await startRun("portfolio", "/api/portfolio/run", { strategy_id: strategyId }, { tickers, strategy_id: strategyId, as_of: null });
    } catch (err) {
      setError(message(err));
    } finally {
      setStarting(false);
    }
  }

  const tableTickers = runTickers.length ? runTickers : holdings.map((h) => h.ticker);
  const results = Object.values(rows);
  const count = (s: string) => results.filter((r) => r.stance === s).length;
  const done = results.length;

  return (
    <div className="page page-wide">
      <PageHeader title="Portfolio" subtitle="Research every holding under one strategy and see which ones need a closer look." />
      <ErrorAlert error={error || runError || ""} />

      <div className="split">
        <div className="split-side side-stack">
        <form className="panel-card side-form" onSubmit={run}>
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
              {running ? <><Loader2 size={16} className="spin" aria-hidden="true" /> Researching {liveDone} of {latestLive?.params.tickers?.length ?? holdings.length}</> : holdings.length ? `Research ${holdings.length} holding${holdings.length === 1 ? "" : "s"}` : "Research holdings"}
            </button>
            <button type="button" className="btn btn-ghost btn-block" disabled={running}
              onClick={() => save().catch((e) => setError(message(e)))}>
              {saved ? <><Check size={16} aria-hidden="true" /> Holdings saved</> : "Save holdings"}
            </button>
          </div>
        </form>
        {history.length > 0 && (
          <section className="panel-card past-reviews" aria-labelledby="past-reviews">
            <h2 className="card-title" id="past-reviews">Past reviews</h2>
            <ul>
              {history.map((h) => (
                <li key={h.run_id}>
                  <Link to={`/portfolio?run=${h.run_id}`} className={h.run_id === shownId ? "past-review is-current" : "past-review"}
                    aria-current={h.run_id === shownId ? "true" : undefined}>
                    <span className="past-top"><strong>{when(h.created_at)}</strong><span>{strategies.find((x) => x.id === h.strategy_id)?.name ?? h.strategy_id}</span></span>
                    <span className="past-tickers">{tickerList(h.tickers, 5)}</span>
                    <StanceMix counts={h.counts} />
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}
        </div>

        <div className="split-main">
          <dl className="kpis">
            <div><dt>Holdings</dt><dd>{tableTickers.length}</dd></div>
            <div className="kpi-bull"><dt>Bullish</dt><dd>{done ? count("Bullish") : "–"}</dd></div>
            <div className="kpi-neutral"><dt>Neutral</dt><dd>{done ? count("Neutral") : "–"}</dd></div>
            <div className="kpi-bear"><dt>Bearish</dt><dd>{done ? count("Bearish") : "–"}</dd></div>
          </dl>

          {!shownRunning && shown && runTickers.length > 0 && (
            <p className="run-stamp">
              {live ? "Results from this review" : `Review from ${when(stored!.created_at)}`} under
              the {strategies.find((x) => x.id === shownStrategy)?.name ?? shownStrategy} strategy.
              Open a holding to read its memo.
            </p>
          )}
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
                            : shownRunning ? (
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
