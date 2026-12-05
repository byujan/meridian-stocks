import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Briefcase, CheckCircle2, CircleDashed, CircleHelp, Info, MessageSquareText, XCircle } from "lucide-react";
import { getJSON, type Evidence, type MemoRecord } from "../api";
import type { FinancialsData } from "./FinancialsView";
import EvidenceDrawer from "./EvidenceDrawer";
import FinancialsView from "./FinancialsView";
import MarketOdds from "./MarketOdds";
import MemoChat from "./MemoChat";
import { PriceChart, SentimentChart } from "./Charts";
import StanceBadge from "./StanceBadge";

const VERDICT = {
  supported: { icon: CheckCircle2, label: "Supported by source" },
  partially: { icon: CircleDashed, label: "Partly supported" },
  unsupported: { icon: XCircle, label: "Not supported by source" },
} as const;

const RULE = {
  pass: { icon: CheckCircle2, label: "Meets" },
  fail: { icon: XCircle, label: "Misses" },
  unknown: { icon: CircleHelp, label: "Not enough data" },
} as const;

const SECTIONS = [
  { id: "summary", label: "Summary" },
  { id: "strategy", label: "Strategy fit" },
  { id: "market", label: "Price and news" },
  { id: "odds", label: "Market odds" },
  { id: "claims", label: "Claims and sources" },
];
const SOURCE_LABEL: Record<string, string> = { news: "News", filing: "Filing", price: "Price", fundamental: "Financials", market: "Market odds" };

function longDate(iso: string) {
  return new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { month: "long", day: "numeric", year: "numeric" });
}

function Meter({ label, value, display, tone }: { label: string; value: number; display: string; tone: "brand" | "bull" | "warn" }) {
  return (
    <div className="meter">
      <div className="meter-row"><span>{label}</span><strong>{display}</strong></div>
      <div className={`meter-track tone-${tone}`}><span style={{ width: `${Math.round(value * 100)}%` }} /></div>
    </div>
  );
}

/** Highlights the section currently in view. */
function useActiveSection(ids: string[]) {
  const [active, setActive] = useState(ids[0]);
  useEffect(() => {
    const obs = new IntersectionObserver(
      (entries) => {
        const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible[0]) setActive(visible[0].target.id);
      },
      { rootMargin: "-120px 0px -55% 0px" },
    );
    ids.forEach((id) => { const el = document.getElementById(id); if (el) obs.observe(el); });
    // At the very bottom the last section may never reach the trigger line; treat it as active.
    const onScroll = () => {
      if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) setActive(ids[ids.length - 1]);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => { obs.disconnect(); window.removeEventListener("scroll", onScroll); };
  }, [ids]);
  return active;
}

export default function MemoView({ record }: { record: MemoRecord }) {
  const [open, setOpen] = useState<Evidence | null>(null);
  const close = useCallback(() => setOpen(null), []);
  const [chatOpen, setChatOpen] = useState(false);
  const [view, setView] = useState<"memo" | "financials">("memo");
  const closeChat = useCallback(() => setChatOpen(false), []);
  // SEC figures for the Financials tab. They are also sources the chat can cite, so they are loaded up front
  // and merged with the memo's own evidence (the memo's copy wins when both have an ID).
  const [fin, setFin] = useState<FinancialsData | null>(null);
  const [finError, setFinError] = useState("");
  useEffect(() => {
    setFin(null); setFinError("");
    getJSON<FinancialsData>(`/api/memos/${record.id}/financials`).then(setFin)
      .catch((e) => setFinError(e instanceof Error ? e.message : String(e)));
  }, [record.id]);
  const evidence = useMemo(() => new Map([...(fin?.sources ?? []), ...record.evidence].map((e) => [e.id, e])), [record, fin]);
  const hasOdds = !!record.markets && (record.markets.macro.length > 0 || record.markets.company.length > 0);
  const sections = useMemo(() => SECTIONS.filter((s) => s.id !== "odds" || hasOdds), [hasOdds]);
  const ids = useMemo(() => sections.map((s) => s.id), [sections]);
  const active = useActiveSection(ids);
  const m = record.memo;
  const t = record.trace.totals;
  const rules = record.analysts.strategy?.rules ?? [];
  const verdicts = record.verification.verdicts;
  const supported = verdicts.filter((v) => v.verdict === "supported").length;
  const passed = rules.filter((r) => r.result === "pass").length;
  const sentiment = record.sentiment.mean;

  const sources = (refs: string[]) =>
    refs.length === 0 ? <span className="source-missing">No source</span> : refs.map((id) => (
      <button key={id} type="button" className="source" onClick={() => setOpen(evidence.get(id) ?? null)}
        disabled={!evidence.has(id)} title={evidence.get(id)?.title ?? "Source not available"}>
        {SOURCE_LABEL[evidence.get(id)?.kind ?? ""] ?? "Financials"}
        <span className="source-id">{id.split(":").slice(1).join(":")}</span>
      </button>
    ));

  const jump = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });

  return (
    <article className="memo reveal">
      <header className="memo-hero">
        <div>
          <p className="memo-kicker">{record.strategy_name} strategy memo, as of {longDate(record.as_of)}</p>
          <h1 className="memo-title"><span>{record.ticker}</span> {record.company}</h1>
          {record.portfolio_run_id && (
            <Link to={`/portfolio?run=${record.portfolio_run_id}`} className="memo-review-link">
              <Briefcase size={14} aria-hidden="true" /> Part of a portfolio review. See all holdings
            </Link>
          )}
        </div>
      </header>

      <nav className="memo-nav" aria-label="Memo">
        <div className="memo-tabs" role="tablist" aria-label="Memo views">
          {(["memo", "financials"] as const).map((v) => (
            <button key={v} type="button" role="tab" aria-selected={view === v} className={view === v ? "is-on" : ""}
              onClick={() => { setView(v); window.scrollTo({ top: 0 }); }}>
              {v === "memo" ? "Memo" : "Financials"}
            </button>
          ))}
        </div>
        {view === "memo" && sections.map((s) => (
          <button key={s.id} type="button" className={active === s.id ? "is-active" : ""} aria-current={active === s.id ? "true" : undefined}
            onClick={() => jump(s.id)}>
            {s.label}
          </button>
        ))}
      </nav>

      {view === "financials" ? (
        <FinancialsView record={record} data={fin} error={finError} evidence={evidence} onSource={setOpen}
          onAsk={() => setChatOpen(true)} />
      ) : (
      <div className="memo-layout">
        <div className="memo-main">
          {record.low_reliability && (
            <div className="alert alert-warning" role="note">
              <AlertTriangle size={18} aria-hidden="true" />
              <p>More than 30% of this memo's claims couldn't be matched to their sources. Treat its conclusions with caution.</p>
            </div>
          )}
          {record.gaps.length > 0 && (
            <div className="alert alert-info" role="note">
              <Info size={18} aria-hidden="true" />
              <p>Some data was unavailable, so confidence is capped at 50%: {record.gaps.join("; ")}.</p>
            </div>
          )}

          <section id="summary" className="memo-section">
            <h2 className="section-title">Thesis</h2>
            <p className="prose-lead">{m.thesis}</p>
            <div className="cases">
              <div className="case case-bull"><h3>Bull case</h3><p className="prose">{m.bull_case}</p></div>
              <div className="case case-bear"><h3>Bear case</h3><p className="prose">{m.bear_case}</p></div>
            </div>
            {m.risks.length > 0 && (
              <>
                <h3 className="sub-title">Key risks</h3>
                <ul className="risks">{m.risks.map((r, i) => <li key={i}>{r}</li>)}</ul>
              </>
            )}
          </section>

          <section id="strategy" className="memo-section">
            <div className="section-head">
              <h2 className="section-title">Fit with the {record.strategy_name.toLowerCase()} strategy</h2>
              {rules.length > 0 && <span className="section-count">{passed} of {rules.length} rules met</span>}
            </div>
            <p className="prose">{m.strategy_fit_summary}</p>
            {rules.length > 0 && (
              <ul className="rules">
                {rules.map((r, i) => {
                  const R = RULE[r.result];
                  return (
                    <li key={i} className={`rule rule-${r.result}`}>
                      <R.icon size={18} aria-hidden="true" />
                      <span className="rule-text"><span className="visually-hidden">{R.label}: </span>{r.rule}</span>
                      <span className="rule-sources">{sources(r.evidence_ids)}</span>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <section id="market" className="memo-section">
            <h2 className="section-title">Price and news</h2>
            <div className="charts">
              <figure className="panel"><figcaption>Price, past year</figcaption><PriceChart data={record.price_series} /></figure>
              <figure className="panel"><figcaption>News sentiment by day</figcaption><SentimentChart data={record.sentiment.trend} /></figure>
            </div>
          </section>

          {hasOdds && (
            <section id="odds" className="memo-section">
              <h2 className="section-title">Market odds</h2>
              <MarketOdds record={record} evidence={evidence} onSource={setOpen} />
            </section>
          )}

          <section id="claims" className="memo-section">
            <div className="section-head">
              <h2 className="section-title">Claims and sources</h2>
              <span className="section-count">{supported} of {verdicts.length} verified</span>
            </div>
            <p className="section-note">Each claim was checked against the source it cites. Select a source to read it.</p>
            <ul className="claims">
              {verdicts.map((v) => {
                const V = VERDICT[v.verdict];
                return (
                  <li key={v.index} className={`claim claim-${v.verdict}`}>
                    <V.icon size={18} aria-label={V.label} />
                    <div>
                      <p>{v.text}</p>
                      {v.verdict !== "supported" && <p className="claim-reason">{v.reason}</p>}
                    </div>
                    <span className="claim-sources">{sources(v.evidence_ids)}</span>
                  </li>
                );
              })}
            </ul>
          </section>

          <footer className="memo-foot">
            <p>{record.disclaimer}</p>
          </footer>
        </div>

        <aside className="memo-aside" aria-label="Memo at a glance">
          <div className="verdict-card">
            <p className="verdict-label">Verdict</p>
            <StanceBadge stance={m.stance} size="lg" />
            <Meter label="Confidence" value={m.confidence} display={`${Math.round(m.confidence * 100)}%`} tone="brand" />
            <Meter label="Claims verified" value={verdicts.length ? supported / verdicts.length : 0}
              display={`${supported} of ${verdicts.length}`} tone={record.low_reliability ? "warn" : "bull"} />
            <dl className="facts">
              <div><dt>Strategy rules met</dt><dd>{rules.length ? `${passed} of ${rules.length}` : "None"}</dd></div>
              <div><dt>News sentiment</dt><dd>{sentiment === null ? "No news" : `${sentiment > 0 ? "+" : ""}${sentiment.toFixed(2)}`}</dd></div>
              <div><dt>Sources gathered</dt><dd>{record.evidence.length}</dd></div>
            </dl>
            <button type="button" className="btn btn-primary btn-block" onClick={() => setChatOpen(true)} aria-expanded={chatOpen}>
              <MessageSquareText size={16} aria-hidden="true" /> Ask about this memo
            </button>
          </div>
          <p className="run-meta">
            Written in {Math.round(record.duration_s)}s with {t.llm_calls} model calls and {t.tool_calls} follow-up lookups,
            about ${t.cost_usd.toFixed(2)} at list price.{record.over_target && " Took longer than the 2-minute target."}
          </p>
        </aside>
      </div>
      )}

      {!chatOpen && (
        <button type="button" className={view === "financials" ? "chat-fab is-always" : "chat-fab"} onClick={() => setChatOpen(true)}>
          <MessageSquareText size={18} aria-hidden="true" /> Ask about this memo
        </button>
      )}
      <MemoChat record={record} evidence={evidence} open={chatOpen} onClose={closeChat} onSource={setOpen} sourceOpen={open !== null} />
      <EvidenceDrawer evidence={open} onClose={close} />
    </article>
  );
}
