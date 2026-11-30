import { useState } from "react";
import type { Evidence, MemoRecord } from "../api";
import { PriceChart, SentimentChart } from "./Charts";
import StanceBadge from "./StanceBadge";

const VERDICT_ICON = { supported: "✓", partially: "◐", unsupported: "⚠" } as const;

export default function MemoView({ record }: { record: MemoRecord }) {
  const [open, setOpen] = useState<Evidence | null>(null);
  const evidence = new Map(record.evidence.map((e) => [e.id, e]));
  const m = record.memo;
  const t = record.trace.totals;
  const rules = record.analysts.strategy?.rules ?? [];

  const chip = (id: string) => (
    <button key={id} className="chip" onClick={() => setOpen(evidence.get(id) ?? null)}>{id}</button>
  );

  return (
    <article className="memo">
      <header className="memo-head">
        <div>
          <h2>{record.ticker} <span className="muted">· {record.company}</span></h2>
          <p className="muted">{record.strategy_name} strategy · as of {record.as_of}</p>
        </div>
        <div className="memo-scores">
          <StanceBadge stance={m.stance} />
          <span title="How strong and consistent the evidence is">{Math.round(m.confidence * 100)}% confidence</span>
          <span title="Share of claims the verifier found supported by their cited sources">
            {Math.round(record.faithfulness * 100)}% claims verified
          </span>
        </div>
      </header>

      {record.low_reliability && (
        <div className="banner warn">Low reliability: more than 30% of this memo's claims could not be verified against sources. Treat with caution.</div>
      )}
      {record.gaps.length > 0 && <div className="banner info">Missing data: {record.gaps.join("; ")}</div>}

      <section><h3>Thesis</h3><p>{m.thesis}</p></section>
      <div className="two-col">
        <section><h3>Bull case</h3><p>{m.bull_case}</p></section>
        <section><h3>Bear case</h3><p>{m.bear_case}</p></section>
      </div>
      <section><h3>Risks</h3><ul>{m.risks.map((r, i) => <li key={i}>{r}</li>)}</ul></section>

      <section>
        <h3>Strategy fit</h3>
        <p>{m.strategy_fit_summary}</p>
        {rules.length > 0 && (
          <table className="rules">
            <tbody>
              {rules.map((r, i) => (
                <tr key={i}><td className={`rule-${r.result}`}>{r.result}</td><td>{r.rule}</td><td>{r.evidence_ids.map(chip)}</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <div className="two-col">
        <section><h3>Price (1 year)</h3><PriceChart data={record.price_series} /></section>
        <section>
          <h3>News sentiment{record.sentiment.mean !== null && ` (mean ${record.sentiment.mean.toFixed(2)})`}</h3>
          <SentimentChart data={record.sentiment.trend} />
        </section>
      </div>

      <section>
        <h3>Claims and sources</h3>
        <ul className="claims">
          {record.verification.verdicts.map((v) => (
            <li key={v.index} className={`claim-${v.verdict}`} title={v.reason}>
              <span className="verdict">{VERDICT_ICON[v.verdict]}</span> {v.text} {v.evidence_ids.map(chip)}
            </li>
          ))}
        </ul>
      </section>

      {open && (
        <aside className="evidence-panel">
          <button className="close" onClick={() => setOpen(null)}>×</button>
          <p className="muted">{open.id}{open.date ? ` · ${open.date}` : ""}</p>
          <h4>{open.title}</h4>
          <p className="evidence-content">{open.content}</p>
          {open.url && /^https?:\/\//.test(open.url) && <a href={open.url} target="_blank" rel="noreferrer">Open source ↗</a>}
        </aside>
      )}

      <footer className="memo-foot">
        <p>{record.disclaimer}</p>
        <p className="muted">
          {record.duration_s}s · {t.llm_calls} model calls · {t.tool_calls} follow-up lookups ·
          {" "}{(t.input_tokens + t.output_tokens).toLocaleString()} tokens · ~${t.cost_usd.toFixed(3)} at list price
        </p>
        {record.over_target && <p className="muted">Took longer than the 2-minute target.</p>}
      </footer>
    </article>
  );
}
