import { useEffect, useState } from "react";
import { Check } from "lucide-react";
import type { StepEvent } from "../api";

/** The five pipeline stages, in run order. */
export const STAGES = [
  { key: "gather", label: "Gather data", hint: "Prices, SEC filings, reported financials and news" },
  { key: "sentiment", label: "Score news", hint: "Each headline rated for shareholders" },
  { key: "analysts", label: "Analyst reviews", hint: "News, fundamentals and strategy fit, in parallel" },
  { key: "lead", label: "Lead analyst", hint: "Follows up on open questions and writes the memo" },
  { key: "verifier", label: "Fact check", hint: "Every claim checked against its source" },
];

type State = "waiting" | "running" | "done";

function elapsedLabel(s: number) {
  const m = Math.floor(s / 60);
  return m ? `${m}m ${String(s % 60).padStart(2, "0")}s` : `${s}s`;
}

export default function RunProgress({ steps, ticker, strategy, startedAt }: { steps: StepEvent[]; ticker: string; strategy: string; startedAt?: number }) {
  const [elapsed, setElapsed] = useState(() => (startedAt ? Math.max(0, Math.round((Date.now() - startedAt) / 1000)) : 0));
  useEffect(() => {
    const start = startedAt ?? Date.now();
    const id = window.setInterval(() => setElapsed(Math.round((Date.now() - start) / 1000)), 1000);
    return () => window.clearInterval(id);
  }, []);

  const state = (key: string): State => {
    const mine = steps.filter((s) => s.step === key);
    if (mine.some((s) => s.status === "done")) return "done";
    return mine.length ? "running" : "waiting";
  };
  const detail = (key: string) => [...steps].reverse().find((s) => s.step === key && s.detail)?.detail;
  const done = STAGES.filter((s) => state(s.key) === "done").length;
  const current = STAGES.find((s) => state(s.key) === "running") ?? STAGES.find((s) => state(s.key) === "waiting");
  const pct = Math.round(((done + (current && state(current.key) === "running" ? 0.5 : 0)) / STAGES.length) * 100);
  const followUps = steps.filter((s) => s.step === "lead:tool");
  const analysts = steps.filter((s) => s.step.startsWith("analyst:"));

  return (
    <section className="run" aria-live="polite" aria-label={`Researching ${ticker}`}>
      <div className="run-card">
        <div className="run-top">
          <div>
            <p className="run-eyebrow">Writing a {strategy.toLowerCase()} memo</p>
            <h2 className="run-ticker">{ticker}</h2>
          </div>
          <div className="run-timer" aria-label={`Elapsed ${elapsedLabel(elapsed)}`}>
            <span>{elapsedLabel(elapsed)}</span>
            <small>usually about 2 minutes</small>
          </div>
        </div>
        <div className="run-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
          <span style={{ width: `${Math.max(pct, 4)}%` }} />
        </div>
        <ol className="run-stages">
          {STAGES.map((stage, i) => {
            const st = state(stage.key);
            let note = st === "waiting" ? stage.hint : detail(stage.key) ?? stage.hint;
            if (stage.key === "analysts" && analysts.length) note = analysts.map((a) => `${a.step.slice(8)} ${a.detail}`).join(", ");
            if (stage.key === "lead" && followUps.length) note = `Looked up ${followUps.map((f) => f.detail.split(" ")[0].replace(/_/g, " ")).join(", ")}`;
            return (
              <li key={stage.key} className={`run-stage is-${st}`}>
                <span className="run-dot" aria-hidden="true">{st === "done" ? <Check size={13} strokeWidth={3} /> : i + 1}</span>
                <div>
                  <p className="run-label">{stage.label}<span className="visually-hidden">, {st}</span></p>
                  <p className="run-note">{note}</p>
                </div>
              </li>
            );
          })}
        </ol>
      </div>
      <div className="ghost-memo" aria-hidden="true">
        <span className="g1" /><span className="g2" /><span className="g3" /><span className="g4" /><span className="g5" />
      </div>
    </section>
  );
}
