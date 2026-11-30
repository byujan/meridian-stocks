import type { Stance } from "../api";

export default function StanceBadge({ stance }: { stance: Stance | null | undefined }) {
  if (!stance) return <span className="badge">—</span>;
  return <span className={`badge badge-${stance.toLowerCase()}`}>{stance}</span>;
}
