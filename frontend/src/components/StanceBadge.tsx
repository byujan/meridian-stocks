import { ArrowDownRight, ArrowRight, ArrowUpRight } from "lucide-react";
import type { Stance } from "../api";

const ICON = { Bullish: ArrowUpRight, Neutral: ArrowRight, Bearish: ArrowDownRight } as const;

export default function StanceBadge({ stance, size = "md" }: { stance: Stance | null | undefined; size?: "sm" | "md" | "lg" }) {
  if (!stance) return <span className={`stance stance-none stance-${size}`}>Pending</span>;
  const Icon = ICON[stance];
  return (
    <span className={`stance stance-${stance.toLowerCase()} stance-${size}`}>
      <Icon size={size === "lg" ? 18 : 14} strokeWidth={2} aria-hidden="true" />
      {stance}
    </span>
  );
}
