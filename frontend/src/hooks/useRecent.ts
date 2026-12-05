import { useEffect, useState } from "react";
import { getJSON, type MemoSummary, type PortfolioRunSummary, type Stance } from "../api";
import { MEMOS_CHANGED } from "./useDocumentTitle";

/** A memo on its own, or a portfolio review: memos written together and read together. */
export type RecentItem =
  | { kind: "memo"; memo: MemoSummary }
  | { kind: "review"; runId: string; createdAt: string; strategyId: string; tickers: string[]; memos: MemoSummary[];
      counts: Record<Stance, number> };

export function groupRecent(memos: MemoSummary[], runs: PortfolioRunSummary[]): RecentItem[] {
  const byRun = new Map(runs.map((r) => [r.run_id, r]));
  const groups = new Map<string, Extract<RecentItem, { kind: "review" }>>();
  const items: RecentItem[] = [];
  for (const m of memos) { // newest first, so a review sits where its newest memo would
    const id = m.portfolio_run_id;
    if (!id) { items.push({ kind: "memo", memo: m }); continue; }
    let g = groups.get(id);
    if (!g) {
      const r = byRun.get(id);
      g = { kind: "review", runId: id, createdAt: r?.created_at ?? m.created_at, strategyId: r?.strategy_id ?? m.strategy_id,
        tickers: r?.tickers ?? [], memos: [], counts: { Bullish: 0, Neutral: 0, Bearish: 0 } };
      groups.set(id, g);
      items.push(g);
    }
    g.memos.push(m);
    if (m.stance) g.counts[m.stance] += 1;
  }
  for (const g of groups.values()) if (g.tickers.length === 0) g.tickers = g.memos.map((m) => m.ticker).sort(); // review still running
  return items;
}

/** Recent memos with portfolio reviews grouped, refreshed whenever memos change. */
export function useRecent(): RecentItem[] | null {
  const [items, setItems] = useState<RecentItem[] | null>(null);
  useEffect(() => {
    const load = () => Promise.all([
      getJSON<MemoSummary[]>("/api/memos").catch(() => [] as MemoSummary[]),
      getJSON<PortfolioRunSummary[]>("/api/portfolio/runs").catch(() => [] as PortfolioRunSummary[]),
    ]).then(([m, r]) => setItems(groupRecent(m, r)));
    load();
    window.addEventListener(MEMOS_CHANGED, load);
    return () => window.removeEventListener(MEMOS_CHANGED, load);
  }, []);
  return items;
}

export const tickerList = (tickers: string[], max = 4) =>
  tickers.length <= max ? tickers.join(", ") : `${tickers.slice(0, max).join(", ")} +${tickers.length - max}`;
