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
  /** Kalshi prediction-market odds at the time of writing; empty for memos dated in the past. */
  markets?: { as_of_time?: string | null; note?: string; macro: MarketEvent[]; company: MarketEvent[] } | null;
  /** The AI analysis on the Financials tab, once written. */
  financial_analysis?: FinancialAnalysis | null;
  /** Set when the memo was written as part of a portfolio review. */
  portfolio_run_id?: string | null;
}
export interface FinancialAnalysis { text: string; created_at: string; model: string; citations: string[] }
export type AnalysisEvent =
  | { type: "delta"; text: string }
  | { type: "done"; analysis: FinancialAnalysis }
  | { type: "error"; message: string };
export interface MarketEvent {
  event: string; series: string; title: string; sub_title: string; closes: string; volume: number; ladder: boolean;
  outcomes: { label: string; prob: number }[]; topic?: string; evidence_id?: string;
}
export interface MemoSummary { id: string; ticker: string; strategy_id: string; as_of: string; created_at: string; stance: Stance | null; faithfulness: number | null; rules_met?: number; rules_total?: number; portfolio_run_id?: string | null }
export interface PortfolioRunSummary {
  run_id: string; created_at: string; strategy_id: string; tickers: string[];
  counts: { Bullish: number; Neutral: number; Bearish: number; failed: number };
}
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
export interface ChatTurn { role: "user" | "assistant"; content: string }
export type ChatEvent =
  | { type: "delta"; text: string }
  | { type: "done"; citations: string[]; unknown_citations: string[] }
  | { type: "error"; message: string };
export type RunEvent = StepEvent | MemoEvent | ErrorEvent | PortfolioRow | PortfolioSummaryEvent;

export const UNAUTHORIZED = "meridian:unauthorized";

async function errorText(res: Response): Promise<string> {
  // A 401 outside the auth endpoints means the session ended; the app shows the sign-in screen.
  if (res.status === 401 && !new URL(res.url, location.origin).pathname.startsWith("/api/auth/")) {
    window.dispatchEvent(new Event(UNAUTHORIZED));
  }
  const text = await res.text();
  try {
    const detail = JSON.parse(text).detail;
    if (Array.isArray(detail)) return detail.map((d: { msg?: string }) => d.msg ?? String(d)).join("; ");
    return detail ?? text;
  } catch { return text || res.statusText; }
}

export interface User { id: string; username: string; created_at: string }

export async function postJSON<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) });
  if (!res.ok) throw new Error(await errorText(res));
  return res.json();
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

export interface RunSummary {
  id: string; kind: "research" | "portfolio" | "analysis"; status: "running" | "done" | "error"; created_at: string; event_count: number;
  params: { ticker?: string; tickers?: string[]; strategy_id: string; as_of: string | null };
}
export interface PortfolioResult {
  run_id: string; tickers: string[]; strategy_id: string; as_of: string | null; created_at: string;
  rows: PortfolioRow[]; summary: PortfolioSummaryEvent | null;
}

/** Read a Server-Sent Events stream of `data: <json>` messages. POSTs `body`, or GETs when body is undefined. */
export async function streamEvents<E = RunEvent>(path: string, body: unknown, onEvent: (e: E) => void, signal?: AbortSignal,
  onResponse?: (res: Response) => void): Promise<void> {
  const init: RequestInit = body === undefined ? { signal }
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal };
  const res = await fetch(path, init);
  if (!res.ok || !res.body) throw new Error(await errorText(res));
  onResponse?.(res);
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
      if (data) onEvent(JSON.parse(data) as E);
    }
  }
}

/** Turn backend/exception text into a plain-language message plus the raw detail. */
export function friendlyError(raw: string): { message: string; detail?: string } {
  const r = raw.toLowerCase();
  if (r.includes("authenticationerror") || r.includes("invalid user key") || r.includes("parley_api_key"))
    return { message: "Meridian couldn't sign in to the AI service. Add a valid PARLEY_API_KEY to backend/.env and restart the backend.", detail: raw };
  if (r.includes("ratelimit") || r.includes("429"))
    return { message: "The AI service is rate-limiting requests. Wait a minute and try again.", detail: raw };
  if (r.includes("runtimeout") || r.includes("exceeded"))
    return { message: "This run took longer than five minutes and was stopped. Try again; cached data makes repeat runs faster.", detail: raw };
  if (r.includes("failed to fetch") || r.includes("networkerror") || r.includes("econnrefused"))
    return { message: "Meridian can't reach its backend. Make sure it's running on port 8000.", detail: raw };
  return { message: raw };
}
