import type { FormEvent } from "react";
import { Search } from "lucide-react";
import type { Strategy } from "../api";

type Props = {
  ticker: string; setTicker: (v: string) => void;
  strategyId: string; setStrategyId: (v: string) => void;
  asOf: string; setAsOf: (v: string) => void;
  strategies: Strategy[]; running: boolean;
  onSubmit: (e: FormEvent) => void;
  variant: "hero" | "compact";
};

export default function ResearchForm(p: Props) {
  const today = new Date().toISOString().slice(0, 10);
  return (
    <form className={`research-form research-form-${p.variant}`} onSubmit={p.onSubmit} role="search">
      <label className="search-field">
        <Search size={p.variant === "hero" ? 20 : 16} aria-hidden="true" />
        <span className="visually-hidden">Ticker</span>
        <input value={p.ticker} onChange={(e) => p.setTicker(e.target.value.toUpperCase())}
          placeholder={p.variant === "hero" ? "Enter a ticker, such as AAPL" : "Ticker"}
          autoComplete="off" spellCheck={false} maxLength={10} disabled={p.running} />
      </label>
      <label className="field">
        {p.variant === "hero" ? <span className="field-label">Strategy</span> : <span className="visually-hidden">Strategy</span>}
        <select value={p.strategyId} onChange={(e) => p.setStrategyId(e.target.value)} disabled={p.running}>
          {p.strategies.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      </label>
      <label className="field">
        {p.variant === "hero" ? <span className="field-label">As of <span className="optional">optional</span></span> : <span className="visually-hidden">As of date</span>}
        <input type="date" value={p.asOf} max={today} onChange={(e) => p.setAsOf(e.target.value)} disabled={p.running} />
      </label>
      <button type="submit" className="btn btn-primary" disabled={p.running}>
        {p.running ? "Researching…" : p.variant === "hero" ? "Write memo" : "Research"}
      </button>
    </form>
  );
}
