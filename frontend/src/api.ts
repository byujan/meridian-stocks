export type Stance = "Bullish" | "Neutral" | "Bearish";
export interface Claim { text: string; evidence_ids: string[] }
export interface RuleCheck { rule: string; result: "pass" | "fail" | "unknown"; evidence_ids: string[] }
export interface AnalystReport { summary: string; claims: Claim[]; signal: number; insufficient_data: boolean; rules: RuleCheck[] }
export interface Memo {
  stance: Stance; confidence: number; thesis: string; bull_case: string; bear_case: string;
  risks: string[]; strategy_fit_summary: string; claims: Claim[];
}
export interface Verdict { index: number; text: string; evidence_ids: string[]; verdict: "supported" | "partially" | "unsupported"; reason: string }
export interface Evidence { id: string; kind: string; title: string; content: string; date?: string | null; url?: string | null }
export interface TraceTotals { llm_calls: number; input_tokens: number; output_tokens: number; cost_usd: number; llm_seconds: number; tool_calls: number }
export interface MemoRecord {
  id: string; ticker: string; company: string; strategy_id: string; strategy_name: string; as_of: string; created_at: string;
  stance: Stance; confidence: number; faithfulness: number; low_reliability: boolean; memo: Memo;
  analysts: Record<string, AnalystReport>;
  verification: { verdicts: Verdict[]; faithfulness: number; unsupported_rate: number; low_reliability: boolean };
  sentiment: { mean: number | null; n: number; trend: { date: string; score: number; n: number }[] };
  price_series: { date: string; close: number }[];
  evidence: Evidence[];
  trace: { totals: TraceTotals; tool_calls: { tool: string; input: Record<string, unknown> }[] };
  gaps: string[]; disclaimer: string; duration_s: number; over_target?: boolean;
}
export interface MemoSummary { id: string; ticker: string; strategy_id: string; as_of: string; created_at: string; stance: Stance | null; faithfulness: number | null }
export interface Strategy { id: string; name: string; description: string; rules: string[] }
export interface Holding { ticker: string; shares: number | null }

export interface StepEvent { type: "step"; step: string; status: "running" | "done"; detail: string; ticker?: string }
export interface MemoEvent { type: "memo"; memo_id: string; record: MemoRecord }
export interface ErrorEvent { type: "error"; message: string; ticker?: string }
export interface PortfolioRow {
  type: "portfolio_row"; ticker: string; memo_id?: string; stance?: Stance; confidence?: number;
  faithfulness?: number; low_reliability?: boolean; thesis?: string; error?: string;
}
export interface PortfolioSummaryEvent { type: "portfolio_summary"; summary: string; flagged: { ticker: string; reason: string }[] }
export type RunEvent = StepEvent | MemoEvent | ErrorEvent | PortfolioRow | PortfolioSummaryEvent;

async function errorText(res: Response): Promise<string> {
  const text = await res.text();
  try { return JSON.parse(text).detail ?? text; } catch { return text || res.statusText; }
}

export async function getJSON<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) throw new Error(await errorText(res));
  return res.json();
}

export async function putJSON<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(path, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) throw new Error(await errorText(res));
  return res.json();
}

/** POST and read a Server-Sent Events stream of `data: <json>` messages. */
export async function streamEvents(path: string, body: unknown, onEvent: (e: RunEvent) => void): Promise<void> {
  const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok || !res.body) throw new Error(await errorText(res));
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const messages = buffer.split(/\r?\n\r?\n/);
    buffer = messages.pop() ?? "";
    for (const msg of messages) {
      const data = msg.split(/\r?\n/).filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trimStart()).join("\n");
      if (data) onEvent(JSON.parse(data) as RunEvent);
    }
  }
}
