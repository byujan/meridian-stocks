import { ExternalLink } from "lucide-react";
import type { Evidence, MarketEvent, MemoRecord } from "../api";

const pct = (p: number) => `${Math.round(p * 100)}%`;
const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });

function EventCard({ e, evidence, onSource }: { e: MarketEvent; evidence: Map<string, Evidence>; onSource: (ev: Evidence) => void }) {
  const ev = e.evidence_id ? evidence.get(e.evidence_id) : undefined;
  return (
    <li className="odds-card">
      <div className="odds-head">
        <div>
          {e.topic && <p className="odds-topic">{e.topic}</p>}
          <h4>{e.title}</h4>
        </div>
        <a href={`https://kalshi.com/markets/${e.series.toLowerCase()}`} target="_blank" rel="noreferrer" aria-label={`${e.title} on Kalshi`}>
          Kalshi <ExternalLink size={12} aria-hidden="true" />
        </a>
      </div>
      <ul className="odds-list">
        {e.outcomes.map((o) => (
          <li key={o.label}>
            <span className="odds-label">{o.label}</span>
            <span className="odds-bar" aria-hidden="true"><span style={{ width: `${Math.max(2, o.prob * 100)}%` }} /></span>
            <strong>{pct(o.prob)}</strong>
          </li>
        ))}
      </ul>
      <p className="odds-foot">
        {e.ladder ? "Odds of exceeding each level. " : ""}Closes {day(e.closes)}, {e.volume.toLocaleString()} contracts traded.
        {ev && <> <button type="button" className="link-btn" onClick={() => onSource(ev)}>Read as a source</button></>}
      </p>
    </li>
  );
}

/** Kalshi odds captured when the memo was written: the macro backdrop and markets on the company itself. */
export default function MarketOdds({ record, evidence, onSource }: {
  record: MemoRecord; evidence: Map<string, Evidence>; onSource: (ev: Evidence) => void;
}) {
  const m = record.markets!;
  return (
    <>
      <p className="section-note">
        What traders on Kalshi, a regulated prediction market, were paying for each outcome
        {m.as_of_time ? ` at ${new Date(m.as_of_time).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}` : ""}.
        A price of 70¢ means traders put about a 70% chance on it. These are bets, not Meridian's forecast.
      </p>
      {m.macro.length > 0 && (
        <div className="odds-group">
          <h3 className="odds-group-title">The economy</h3>
          <ul className="odds-grid">{m.macro.map((e) => <EventCard key={e.event} e={e} evidence={evidence} onSource={onSource} />)}</ul>
        </div>
      )}
      <div className="odds-group">
        <h3 className="odds-group-title">{record.company}</h3>
        {m.company.length > 0
          ? <ul className="odds-grid">{m.company.map((e) => <EventCard key={e.event} e={e} evidence={evidence} onSource={onSource} />)}</ul>
          : <p className="section-note">No active, traded Kalshi markets on {record.ticker} at the time.</p>}
      </div>
    </>
  );
}
