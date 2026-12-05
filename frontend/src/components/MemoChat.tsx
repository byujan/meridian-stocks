import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import Rich from "./Rich";
import { ArrowUp, MessageSquareText, RotateCcw, Square, X } from "lucide-react";
import { friendlyError, streamEvents, type ChatEvent, type ChatTurn, type Evidence, type MemoRecord } from "../api";

interface Turn extends ChatTurn { error?: string; pending?: boolean }


function suggestions(r: MemoRecord): string[] {
  const failed = r.verification.verdicts.some((v) => v.verdict !== "supported");
  const odds = !!r.markets && (r.markets.macro.length > 0 || r.markets.company.length > 0);
  return [
    `Why is the verdict ${r.memo.stance.toLowerCase()}?`,
    "How have revenue and margins changed over the last few years?",
    odds ? "What are prediction markets expecting, and how does it affect this stock?"
      : failed ? "Which claims didn't hold up in the fact-check?" : "What are the biggest risks?",
    r.portfolio_run_id ? "How does this holding compare with the rest of the portfolio?" : "What would have to change for the verdict to flip?",
  ];
}

export default function MemoChat({ record, evidence, open, onClose, onSource, sourceOpen }: {
  record: MemoRecord; evidence: Map<string, Evidence>; open: boolean; onClose: () => void;
  onSource: (e: Evidence) => void; sourceOpen: boolean;
}) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => () => abort.current?.abort(), []);
  useEffect(() => { if (open) inputRef.current?.focus(); }, [open]);
  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns]);
  useEffect(() => {
    if (!open || sourceOpen) return;
    const onKey = (e: globalThis.KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, sourceOpen, onClose]);

  const ask = useCallback(async (history: ChatTurn[]) => {
    const ctrl = new AbortController();
    abort.current = ctrl;
    setBusy(true);
    setTurns([...history, { role: "assistant", content: "", pending: true }]);
    const patch = (fn: (t: Turn) => Turn) => setTurns((ts) => [...ts.slice(0, -1), fn(ts[ts.length - 1])]);
    try {
      await streamEvents<ChatEvent>(`/api/memos/${record.id}/chat`, { messages: history }, (ev) => {
        if (ev.type === "delta") patch((t) => ({ ...t, content: t.content + ev.text }));
        else if (ev.type === "error") patch((t) => ({ ...t, error: ev.message }));
      }, ctrl.signal);
    } catch (err) {
      if (!ctrl.signal.aborted) patch((t) => ({ ...t, error: err instanceof Error ? err.message : String(err) }));
    } finally {
      patch((t) => ({ ...t, pending: false }));
      setBusy(false);
      inputRef.current?.focus();
    }
  }, [record.id]);

  const history = (ts: Turn[]): ChatTurn[] =>
    ts.filter((t) => !t.error && t.content).map(({ role, content }) => ({ role, content }));

  function send(text: string) {
    const q = text.trim();
    if (!q || busy) return;
    setInput("");
    void ask([...history(turns), { role: "user", content: q }]);
  }

  function retry() {
    const ts = turns.slice(0, -1); // drop the failed answer, ask the same question again
    void ask(history(ts));
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(input); }
  }

  if (!open) return null;
  return (
    <aside className="chat" role="dialog" aria-labelledby="chat-title">
      <header className="chat-head">
        <div>
          <h2 id="chat-title">Ask about {record.ticker}</h2>
          <p>Answers come only from this memo, its financials and its {evidence.size} sources.</p>
        </div>
        <div className="chat-head-actions">
          {turns.length > 0 && !busy && (
            <button type="button" className="icon-btn" onClick={() => setTurns([])} aria-label="Start a new conversation" title="New conversation">
              <RotateCcw size={16} />
            </button>
          )}
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close chat"><X size={18} /></button>
        </div>
      </header>

      <div className="chat-log" ref={logRef} aria-live="polite">
        {turns.length === 0 ? (
          <div className="chat-empty">
            <MessageSquareText size={22} aria-hidden="true" />
            <p>Ask about the verdict, the financials, market odds, or what a source actually says.</p>
            <div className="chat-suggestions">
              {suggestions(record).map((s) => (
                <button key={s} type="button" onClick={() => send(s)}>{s}</button>
              ))}
            </div>
          </div>
        ) : turns.map((t, i) => (
          <div key={i} className={`msg msg-${t.role}`}>
            {t.role === "user" ? <p>{t.content}</p> : (
              <>
                {t.content && <Rich text={t.content} evidence={evidence} onSource={onSource} />}
                {t.pending && !t.content && <span className="typing" aria-label="Thinking"><i /><i /><i /></span>}
                {t.error && (
                  <div className="msg-error" role="alert">
                    <p>{friendlyError(t.error).message}</p>
                    {i === turns.length - 1 && <button type="button" className="btn btn-secondary" onClick={retry}>Try again</button>}
                  </div>
                )}
              </>
            )}
          </div>
        ))}
      </div>

      <form className="chat-form" onSubmit={(e) => { e.preventDefault(); send(input); }}>
        <label className="visually-hidden" htmlFor="chat-input">Your question</label>
        <textarea id="chat-input" ref={inputRef} rows={1} value={input} placeholder="Ask about this memo"
          onChange={(e) => setInput(e.target.value)} onKeyDown={onKeyDown} maxLength={4000} />
        {busy ? (
          <button type="button" className="chat-send" onClick={() => abort.current?.abort()} aria-label="Stop answer"><Square size={14} /></button>
        ) : (
          <button type="submit" className="chat-send" disabled={!input.trim()} aria-label="Send question"><ArrowUp size={18} /></button>
        )}
      </form>
      <p className="chat-note">Research, not personal financial advice. Check cited sources before acting.</p>
    </aside>
  );
}
