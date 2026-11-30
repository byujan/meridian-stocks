import type { StepEvent } from "../api";

export default function TraceLog({ steps }: { steps: StepEvent[] }) {
  if (!steps.length) return null;
  return (
    <ol className="trace">
      {steps.map((s, i) => (
        <li key={i} className={`trace-${s.status}`}>
          <span className="trace-icon">{s.status === "done" ? "✓" : "…"}</span>
          <strong>{s.ticker ? `${s.ticker} · ` : ""}{s.step}</strong> {s.detail}
        </li>
      ))}
    </ol>
  );
}
