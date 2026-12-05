import type { Stance } from "../api";

/** A thin bar split by how many holdings landed on each stance, for a portfolio review at a glance. */
export default function StanceMix({ counts }: { counts: Record<Stance, number> }) {
  const total = counts.Bullish + counts.Neutral + counts.Bearish;
  const label = `${counts.Bullish} bullish, ${counts.Neutral} neutral, ${counts.Bearish} bearish`;
  return (
    <span className="stance-mix" role="img" aria-label={label} title={label}>
      {total === 0 ? <span className="mix-empty" /> : (["Bullish", "Neutral", "Bearish"] as Stance[]).map((s) =>
        counts[s] ? <span key={s} className={`mix-${s.toLowerCase()}`} style={{ flexGrow: counts[s] }} /> : null)}
    </span>
  );
}
