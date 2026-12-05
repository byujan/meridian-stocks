import { useEffect, useRef, useState } from "react";
import { ExternalLink, MessageSquareText, RotateCcw, Sparkles } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { friendlyError, streamEvents, type AnalysisEvent, type Evidence, type FinancialAnalysis, type MemoRecord } from "../api";
import Rich from "./Rich";
import { useThemeColors } from "../hooks/useThemeColors";

interface HistoryRow {
  fiscal_year_end: string; filed: string | null; revenue: number | null; net_income: number | null; gross_margin: number | null;
  operating_margin: number | null; eps_diluted: number | null; free_cash_flow: number | null;
}
interface Fundamentals {
  company: string; fiscal_year_end: string | null; filed: string | null; metrics: Record<string, number | null>;
  ttm_end: string | null; ttm_filed: string | null; quarter_end: string | null; quarter_filed: string | null; quarter_form: string | null;
  balance_end: string | null; balance_filed: string | null; balance_form: string | null; history: HistoryRow[];
}
interface Filing { accession: string; form: string; filed: string; url: string }
export interface FinancialsData { fundamentals: Fundamentals; filings: Filing[]; sources: Evidence[] }

const money = (x: number | null | undefined) => {
  if (x === null || x === undefined) return "n/a";
  const a = Math.abs(x);
  const [div, unit] = a >= 1e12 ? [1e12, "T"] : a >= 1e9 ? [1e9, "B"] : a >= 1e6 ? [1e6, "M"] : [1, ""];
  return `${x < 0 ? "−" : ""}$${(a / div).toFixed(div === 1 ? 0 : 2)}${unit}`;
};
const pct = (x: number | null | undefined, signed = false) =>
  x === null || x === undefined ? "n/a" : `${signed && x > 0 ? "+" : ""}${(x * 100).toFixed(1)}%`;
const num = (x: number | null | undefined) => (x === null || x === undefined ? "n/a" : x.toFixed(2));
const date = (iso: string | null | undefined) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "n/a";
const fy = (iso: string) => `FY${iso.slice(2, 4)}`;

function Stat({ label, value, change, note }: { label: string; value: string; change?: number | null; note?: string }) {
  return (
    <div className="fin-stat">
      <dt>{label}</dt>
      <dd>
        <strong>{value}</strong>
        {change !== undefined && change !== null && (
          <span className={change >= 0 ? "fin-up" : "fin-down"}>{pct(change, true)} vs a year earlier</span>
        )}
        {note && <span className="fin-note">{note}</span>}
      </dd>
    </div>
  );
}

function HistoryChart({ rows }: { rows: HistoryRow[] }) {
  const c = useThemeColors();
  const data = rows.map((r) => ({ year: fy(r.fiscal_year_end), revenue: r.revenue, net: r.net_income }));
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barGap={2}>
        <CartesianGrid stroke={c["--chart-grid"]} vertical={false} />
        <XAxis dataKey="year" tick={{ fill: c["--chart-axis"], fontSize: 12 }} tickLine={false} axisLine={false} />
        <YAxis tick={{ fill: c["--chart-axis"], fontSize: 12 }} tickLine={false} axisLine={false} width={56} tickFormatter={(v: number) => money(v)} />
        <Tooltip contentStyle={{ borderRadius: 8, border: "1px solid var(--line)", background: "var(--surface)", color: "var(--text)", fontSize: 13 }}
          formatter={(v, name) => [money(Number(v)), name === "revenue" ? "Revenue" : "Net income"]} cursor={{ fill: c["--chart-grid"] }} />
        <Legend formatter={(v) => (v === "revenue" ? "Revenue" : "Net income")} wrapperStyle={{ fontSize: 13 }} />
        <Bar dataKey="revenue" fill={c["--chart-fill"]} radius={[3, 3, 0, 0]} />
        <Bar dataKey="net" fill={c["--chart-line"]} radius={[3, 3, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

const ROWS: { label: string; key: keyof HistoryRow; fmt: (x: number | null) => string }[] = [
  { label: "Revenue", key: "revenue", fmt: money },
  { label: "Gross margin", key: "gross_margin", fmt: (x) => pct(x) },
  { label: "Operating margin", key: "operating_margin", fmt: (x) => pct(x) },
  { label: "Net income", key: "net_income", fmt: money },
  { label: "Diluted EPS", key: "eps_diluted", fmt: num },
  { label: "Free cash flow", key: "free_cash_flow", fmt: money },
];

/** An analyst-style read of the figures, written by the model from the cited sources on this tab and saved on
 *  the memo. It is written the first time the tab is opened; the job finishes on the server even if you leave. */
function Analysis({ record, evidence, onSource, onAsk }: {
  record: MemoRecord; evidence: Map<string, Evidence>; onSource: (e: Evidence) => void; onAsk: () => void;
}) {
  const [analysis, setAnalysis] = useState<FinancialAnalysis | null>(record.financial_analysis ?? null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const abort = useRef<AbortController | null>(null);

  const write = async () => {
    const ctrl = new AbortController();
    abort.current = ctrl;
    setBusy(true); setError(""); setDraft("");
    try {
      await streamEvents<AnalysisEvent>(`/api/memos/${record.id}/financials/analysis`, {}, (ev) => {
        if (ev.type === "delta") setDraft((d) => d + ev.text);
        else if (ev.type === "done") { setAnalysis(ev.analysis); record.financial_analysis = ev.analysis; }
        else setError(ev.message);
      }, ctrl.signal);
    } catch (err) {
      if (!ctrl.signal.aborted) setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (!ctrl.signal.aborted) setBusy(false);
    }
  };

  useEffect(() => {
    if (!record.financial_analysis) void write();
    return () => abort.current?.abort(); // leaving only stops watching; the server finishes and saves it
  }, [record.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const text = busy ? draft : analysis?.text ?? "";
  return (
    <section className="memo-section fin-ai" aria-labelledby="fin-ai" aria-busy={busy}>
      <div className="fin-ai-head">
        <h2 className="section-title" id="fin-ai"><Sparkles size={16} aria-hidden="true" /> Analysis</h2>
        <div className="fin-ai-actions">
          <button type="button" className="btn btn-secondary" onClick={onAsk}>
            <MessageSquareText size={15} aria-hidden="true" /> Ask a follow-up
          </button>
          {analysis && !busy && (
            <button type="button" className="btn btn-ghost" onClick={() => void write()} title="Write the analysis again">
              <RotateCcw size={15} aria-hidden="true" /> Rewrite
            </button>
          )}
        </div>
      </div>
      {text ? <div className="fin-ai-body prose-sm"><Rich text={text} evidence={evidence} onSource={onSource} /></div>
        : busy ? <p className="fin-ai-wait"><span className="typing" aria-hidden="true"><i /><i /><i /></span> Reading the figures and filings…</p>
        : null}
      {error && (
        <div className="msg-error" role="alert">
          <p>{friendlyError(error).message}</p>
          <button type="button" className="btn btn-secondary" onClick={() => void write()}>Try again</button>
        </div>
      )}
      {analysis && !busy && (
        <p className="fin-basis">
          Written by AI on {new Date(analysis.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })} from
          the SEC figures and excerpts on this tab. Select a source to check it.
        </p>
      )}
    </section>
  );
}

/** The company's reported figures from SEC filings, as they stood on the memo's date, with an AI analysis. */
export default function FinancialsView({ record, data, error, evidence, onSource, onAsk }: {
  record: MemoRecord; data: FinancialsData | null; error: string; evidence: Map<string, Evidence>;
  onSource: (e: Evidence) => void; onAsk: () => void;
}) {
  if (error) return <section className="memo-section"><p className="chart-empty">SEC data couldn't be loaded: {error}</p></section>;
  if (!data) return <div className="ghost-memo" aria-label="Loading financials"><span className="g1" /><span className="g2" /><span className="g3" /></div>;

  const f = data.fundamentals;
  const m = f.metrics;
  if (!f.fiscal_year_end) {
    return <section className="memo-section"><p className="chart-empty">No 10-K had been filed with structured financial data by {date(record.as_of)}.</p></section>;
  }
  const lastClose = record.price_series[record.price_series.length - 1]?.close;
  const ttmBasis = f.ttm_end ? `12 months to ${date(f.ttm_end)}` : `Fiscal year to ${date(f.fiscal_year_end)}`;
  const peEps = f.ttm_end && m.eps_diluted_ttm ? m.eps_diluted_ttm : m.eps_diluted;
  const pe = lastClose && peEps && peEps > 0 ? lastClose / peEps : null;
  const history = [...f.history].reverse(); // oldest first, like a financial statement
  const quarterNote = f.quarter_form === "10-K"
    ? `Fourth quarter to ${date(f.quarter_end)}, from the 10-K (full year minus nine months)`
    : `Quarter to ${date(f.quarter_end)}, ${f.quarter_form ?? "filing"} filed ${date(f.quarter_filed)}`;
  const excerpts = record.evidence.filter((e) => /:(mdna|risk|text)(:\d+)?$/.test(e.id));

  return (
    <div className="fin">
      <p className="fin-intro">
        Reported figures from {f.company}'s SEC filings, as they stood on {date(record.as_of)}. The latest annual report is
        the 10-K for the fiscal year to {date(f.fiscal_year_end)}, filed {date(f.filed)}.
      </p>

      <Analysis record={record} evidence={evidence} onSource={onSource} onAsk={onAsk} />

      <section className="memo-section" aria-labelledby="fin-ttm">
        <h2 className="section-title" id="fin-ttm">Last twelve months</h2>
        <p className="fin-basis">{ttmBasis}{f.ttm_end ? `: last 10-K plus 10-Qs filed through ${date(f.ttm_filed)}` : ""}</p>
        <dl className="fin-grid">
          <Stat label="Revenue" value={money(m.revenue_ttm)} />
          <Stat label="Net income" value={money(m.net_income_ttm)} />
          <Stat label="Operating margin" value={pct(m.operating_margin_ttm)} />
          <Stat label="Free cash flow" value={money(m.free_cash_flow_ttm)} />
          <Stat label="Diluted EPS" value={num(m.eps_diluted_ttm)} />
          <Stat label="P/E ratio" value={pe ? `${pe.toFixed(1)}x` : "n/a"} note={lastClose ? `At the $${lastClose.toFixed(2)} close` : undefined} />
        </dl>
      </section>

      {f.quarter_end && (
        <section className="memo-section" aria-labelledby="fin-q">
          <h2 className="section-title" id="fin-q">Latest quarter</h2>
          <p className="fin-basis">{quarterNote}</p>
          <dl className="fin-grid">
            <Stat label="Revenue" value={money(m.revenue_q)} change={m.revenue_q_yoy} />
            <Stat label="Diluted EPS" value={num(m.eps_diluted_q)} change={m.eps_q_yoy} />
            <Stat label="Gross margin" value={pct(m.gross_margin_q)} />
          </dl>
        </section>
      )}

      <section className="memo-section" aria-labelledby="fin-hist">
        <h2 className="section-title" id="fin-hist">Annual results</h2>
        <p className="fin-basis">
          From 10-K filings{m.revenue_cagr != null ? `. Revenue grew ${pct(m.revenue_cagr)} a year over ${m.revenue_cagr_years} years` : ""}.
        </p>
        {history.length > 1 && <HistoryChart rows={history} />}
        <div className="table-wrap">
          <table className="table fin-table">
            <thead>
              <tr><th scope="col">Fiscal year</th>{history.map((h) => <th key={h.fiscal_year_end} scope="col" className="num" title={`Ended ${date(h.fiscal_year_end)}`}>{fy(h.fiscal_year_end)}</th>)}</tr>
            </thead>
            <tbody>
              {ROWS.map((r) => (
                <tr key={r.key}>
                  <th scope="row">{r.label}</th>
                  {history.map((h) => <td key={h.fiscal_year_end} className="num">{r.fmt(h[r.key] as number | null)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="memo-section" aria-labelledby="fin-bal">
        <h2 className="section-title" id="fin-bal">Balance sheet</h2>
        <p className="fin-basis">At {date(f.balance_end)}, {f.balance_form ?? "filing"} filed {date(f.balance_filed)}</p>
        <dl className="fin-grid">
          <Stat label="Cash and equivalents" value={money(m.cash)} />
          <Stat label="Long-term debt" value={money(m.long_term_debt)} />
          <Stat label="Liabilities to equity" value={m.liabilities_to_equity != null ? `${num(m.liabilities_to_equity)}x` : "n/a"} />
        </dl>
      </section>

      {excerpts.length > 0 && (
        <section className="memo-section" aria-labelledby="fin-ex">
          <h2 className="section-title" id="fin-ex">What management wrote</h2>
          <p className="fin-basis">Passages from the filings that this memo's analysts read. Select one to read it in full.</p>
          <ul className="fin-excerpts">
            {excerpts.map((e) => (
              <li key={e.id}>
                <button type="button" onClick={() => onSource(e)}>
                  <strong>{e.title}</strong>
                  <span>{e.content.slice(0, 180)}…</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="memo-section" aria-labelledby="fin-filings">
        <h2 className="section-title" id="fin-filings">Recent filings</h2>
        <ul className="fin-filings">
          {data.filings.map((x) => (
            <li key={x.accession}>
              <span className="tag">{x.form}</span>
              <span>Filed {date(x.filed)}</span>
              <a href={x.url} target="_blank" rel="noreferrer">Open on SEC.gov <ExternalLink size={13} aria-hidden="true" /></a>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
