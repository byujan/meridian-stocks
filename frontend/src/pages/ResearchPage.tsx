import { FormEvent, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getJSON, streamEvents, type MemoRecord, type MemoSummary, type StepEvent, type Strategy } from "../api";
import ErrorAlert from "../components/ErrorAlert";
import MemoView from "../components/MemoView";
import PageHeader from "../components/PageHeader";
import ResearchForm from "../components/ResearchForm";
import RunProgress, { STAGES } from "../components/RunProgress";
import StanceBadge from "../components/StanceBadge";
import { MEMOS_CHANGED, notifyMemosChanged, useDocumentTitle } from "../hooks/useDocumentTitle";

const EXAMPLES = [
  { ticker: "AAPL", name: "Apple", strategy: "value", why: "Is a mega-cap ever cheap enough?" },
  { ticker: "NVDA", name: "NVIDIA", strategy: "momentum", why: "Is the trend still intact?" },
  { ticker: "KO", name: "Coca-Cola", strategy: "dividend", why: "How safe is the payout?" },
  { ticker: "MSFT", name: "Microsoft", strategy: "growth", why: "Is growth still accelerating?" },
];

const message = (e: unknown) => (e instanceof Error ? e.message : String(e));
const shortDate = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });

export default function ResearchPage() {
  const [params, setParams] = useSearchParams();
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [recent, setRecent] = useState<MemoSummary[] | null>(null);
  const [ticker, setTicker] = useState("");
  const [strategyId, setStrategyId] = useState(() => params.get("strategy") ?? "value");
  const [asOf, setAsOf] = useState("");
  const [steps, setSteps] = useState<StepEvent[]>([]);
  const [run, setRun] = useState<{ ticker: string; strategy: string } | null>(null);
  const [record, setRecord] = useState<MemoRecord | null>(null);
  const [loadingMemo, setLoadingMemo] = useState(false);
  const [error, setError] = useState("");

  useDocumentTitle(record ? `${record.ticker} memo` : run ? `Researching ${run.ticker}` : "Research");
  const strategyName = (id: string) => strategies.find((s) => s.id === id)?.name ?? id;

  useEffect(() => {
    getJSON<Strategy[]>("/api/strategies").then(setStrategies).catch((e) => setError(message(e)));
    const load = () => getJSON<MemoSummary[]>("/api/memos").then(setRecent).catch(() => setRecent([]));
    load();
    window.addEventListener(MEMOS_CHANGED, load);
    return () => window.removeEventListener(MEMOS_CHANGED, load);
  }, []);

  useEffect(() => {
    const id = params.get("memo");
    if (!id) { if (!run) setRecord(null); return; }
    if (id === record?.id) return;
    setLoadingMemo(true); setError("");
    getJSON<MemoRecord>(`/api/memos/${id}`)
      .then((r) => { setRecord(r); setSteps([]); window.scrollTo({ top: 0 }); })
      .catch((e) => setError(message(e)))
      .finally(() => setLoadingMemo(false));
  }, [params]); // eslint-disable-line react-hooks/exhaustive-deps

  async function start(e?: FormEvent, preset?: { ticker: string; strategy: string }) {
    e?.preventDefault();
    const t = (preset?.ticker ?? ticker).trim().toUpperCase();
    const s = preset?.strategy ?? strategyId;
    if (!t) { setError("Enter a ticker to research, such as AAPL."); return; }
    if (preset) { setTicker(t); setStrategyId(s); }
    setRun({ ticker: t, strategy: s }); setSteps([]); setRecord(null); setError("");
    setParams({}, { replace: true });
    window.scrollTo({ top: 0, behavior: "smooth" });
    let ended = false;
    try {
      await streamEvents("/api/research", { ticker: t, strategy_id: s, as_of: asOf || null }, (ev) => {
        if (ev.type === "step") setSteps((prev) => [...prev, ev]);
        else if (ev.type === "memo") { ended = true; setRecord(ev.record); setParams({ memo: ev.memo_id }, { replace: true }); }
        else if (ev.type === "error") { ended = true; setError(ev.message); }
      });
      if (!ended) setError("The run stopped before a memo came back. Check that the backend is still running.");
    } catch (err) {
      setError(message(err));
    } finally {
      setRun(null);
      notifyMemosChanged();
    }
  }

  const form = (variant: "hero" | "compact") => (
    <ResearchForm variant={variant} ticker={ticker} setTicker={setTicker} strategyId={strategyId} setStrategyId={setStrategyId}
      asOf={asOf} setAsOf={setAsOf} strategies={strategies} running={run !== null} onSubmit={(e) => start(e)} />
  );

  // A memo is open, or a run is in progress: compact search lives in the header.
  if (run || record || loadingMemo) {
    return (
      <div className="page page-wide">
        <PageHeader title="Research" subtitle={record ? `${record.company}` : run ? `Researching ${run.ticker}` : "Loading memo"}>
          {form("compact")}
        </PageHeader>
        <ErrorAlert error={error} />
        {run && <RunProgress steps={steps} ticker={run.ticker} strategy={strategyName(run.strategy)} />}
        {!run && loadingMemo && <div className="ghost-memo" aria-label="Loading memo"><span className="g1" /><span className="g2" /><span className="g3" /><span className="g4" /><span className="g5" /></div>}
        {!run && record && <MemoView key={record.id} record={record} />}
      </div>
    );
  }

  return (
    <div className="page page-home">
      <section className="hero">
        <h1>Research a stock the way an analyst would.</h1>
        <p>Pick a ticker and the strategy you follow. Meridian gathers prices, filings and news, then writes a memo
          where every claim links to its source and is fact-checked.</p>
        {form("hero")}
        <ErrorAlert error={error} />
      </section>

      <section className="home-section">
        <h2 className="home-heading">Try one of these</h2>
        <div className="example-grid">
          {EXAMPLES.map((x) => (
            <button key={x.ticker} type="button" className="example-card" onClick={() => start(undefined, x)}>
              <span className="example-avatar" aria-hidden="true">{x.ticker.slice(0, 1)}</span>
              <span className="example-body">
                <span className="example-title"><strong>{x.ticker}</strong> {x.name}</span>
                <span className="example-why">{x.why}</span>
              </span>
              <span className="tag">{strategyName(x.strategy)}</span>
            </button>
          ))}
        </div>
      </section>

      <section className="home-section">
        <h2 className="home-heading">How a memo is made</h2>
        <ol className="pipeline">
          {STAGES.map((s, i) => (
            <li key={s.key}>
              <span className="pipeline-num">{i + 1}</span>
              <strong>{s.label}</strong>
              <span>{s.hint}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className="home-section">
        <h2 className="home-heading">Recent memos</h2>
        {recent === null ? (
          <div className="memo-grid">{[0, 1, 2].map((i) => <div key={i} className="memo-card is-loading" />)}</div>
        ) : recent.length === 0 ? (
          <p className="home-empty">Your memos will appear here after your first run.</p>
        ) : (
          <div className="memo-grid">
            {recent.slice(0, 6).map((m) => (
              <Link key={m.id} to={`/?memo=${m.id}`} className="memo-card">
                <span className="memo-card-top"><strong>{m.ticker}</strong><StanceBadge stance={m.stance} size="sm" /></span>
                <span className="memo-card-meta">{strategyName(m.strategy_id)} strategy</span>
                <span className="memo-card-foot">
                  <span>As of {shortDate(m.as_of)}</span>
                  {m.faithfulness !== null && <span>{Math.round(m.faithfulness * 100)}% verified</span>}
                </span>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
