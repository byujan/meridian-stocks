import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Check, CircleDot, FileText, LineChart, Newspaper, Pencil, Plus, Trash2 } from "lucide-react";
import { getJSON, putJSON, type MemoSummary, type Strategy } from "../api";
import ErrorAlert from "../components/ErrorAlert";
import PageHeader from "../components/PageHeader";
import StanceBadge from "../components/StanceBadge";
import { MEMOS_CHANGED, useDocumentTitle } from "../hooks/useDocumentTitle";

const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

const SUITS: Record<string, string> = {
  value: "For patient investors who want good businesses at a discount and will wait for the market to notice.",
  growth: "For investors who'll pay up for companies whose sales are expanding fast and getting more profitable.",
  momentum: "For investors who follow strength: stocks already rising faster than the market.",
  dividend: "For income investors who want a steady, well-covered payout they can count on.",
};

/** Plain-English "why it matters" for the built-in rules. Rules a user writes show without one. */
const WHY: Record<string, string> = {
  "P/E ratio below 20 (proxy for the market median)": "You pay less for each dollar of profit than for a typical stock.",
  "Positive free cash flow in the latest fiscal year": "The business brings in more cash than it spends, so it isn't living on borrowed money.",
  "Total liabilities-to-equity below 1.5 (proxy for debt/equity below 1)": "Modest debt leaves room to ride out a bad year.",
  "Price more than 15% below its 52-week high": "The stock has fallen from its peak, which is when bargains appear.",
  "Revenue growth year over year above 15%": "Sales are growing much faster than the economy.",
  "Gross margin higher than the prior fiscal year": "Each sale is becoming more profitable, a sign growth isn't being bought with discounts.",
  "News sentiment positive on balance (relevance-weighted mean above 0)": "Recent coverage leans favorable rather than critical.",
  "Price above its 200-day moving average": "The long-term trend is pointing up.",
  "6-month return above SPY's 6-month return": "It has beaten the S&P 500 over the past six months.",
  "News sentiment trend not negative": "Coverage isn't turning sour, which often comes before a trend breaks.",
  "Dividend yield above 2.5%": "The payout is meaningfully higher than the market average.",
  "Diluted EPS exceeds dividends per share (payout covered by earnings)": "Profits cover the dividend, so it doesn't need to be funded with debt.",
  "Dividends per share not cut versus the prior fiscal year": "The company has kept its payout, a sign of commitment to shareholders.",
};

type Source = { label: string; icon: typeof LineChart };
function dataSource(rule: string): Source {
  const r = rule.toLowerCase();
  if (/sentiment|news|headline/.test(r)) return { label: "News", icon: Newspaper };
  if (/price|moving average|return|52-week|spy|momentum/.test(r) && !/p\/e|earnings/.test(r)) return { label: "Price", icon: LineChart };
  return { label: "Financials", icon: FileText };
}

const STEPS = [
  { title: "Pick a strategy", body: "Choose one next to the ticker when you research a stock." },
  { title: "Each rule is checked", body: "Rules are tested against real prices, filings and news, with the source cited." },
  { title: "See how it fits", body: "The memo shows which rules the stock meets and weighs that in its verdict." },
];

const shortDate = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" });

export default function StrategiesPage() {
  useDocumentTitle("Strategies");
  const [strategies, setStrategies] = useState<Strategy[] | null>(null);
  const [memos, setMemos] = useState<MemoSummary[]>([]);
  const [selected, setSelected] = useState("");
  const [editing, setEditing] = useState(false);
  const [rules, setRules] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [justSaved, setJustSaved] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getJSON<Strategy[]>("/api/strategies").then((list) => {
      setStrategies(list);
      if (list[0]) setSelected(list[0].id);
    }).catch((e) => setError(message(e)));
    const load = () => getJSON<MemoSummary[]>("/api/memos").then(setMemos).catch(() => setMemos([]));
    load();
    window.addEventListener(MEMOS_CHANGED, load);
    return () => window.removeEventListener(MEMOS_CHANGED, load);
  }, []);

  const current = strategies?.find((s) => s.id === selected);
  const cleaned = rules.map((r) => r.trim()).filter(Boolean);
  const dirty = editing && current ? JSON.stringify(cleaned) !== JSON.stringify(current.rules) : false;
  const used = memos.filter((m) => m.strategy_id === selected);

  function pick(id: string) {
    if (id === selected) return;
    if (dirty && !window.confirm("Discard your unsaved rule changes?")) return;
    setSelected(id); setEditing(false); setJustSaved(false); setError("");
  }

  function startEdit() {
    if (!current) return;
    setRules(current.rules.length ? current.rules : [""]); setEditing(true); setJustSaved(false);
  }

  function cancelEdit() {
    if (dirty && !window.confirm("Discard your unsaved rule changes?")) return;
    setEditing(false);
  }

  async function save() {
    if (!current) return;
    setSaving(true); setError("");
    try {
      const updated = await putJSON<Strategy>(`/api/strategies/${current.id}`, { rules: cleaned });
      setStrategies((list) => list?.map((s) => (s.id === updated.id ? updated : s)) ?? null);
      setEditing(false); setJustSaved(true);
    } catch (e) {
      setError(message(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="page page-wide">
      <PageHeader title="Strategies"
        subtitle="A strategy is the checklist a memo grades a stock against. The same stock can fit one strategy and miss another." />
      <ErrorAlert error={error} />

      <ol className="how-strip" aria-label="How strategies work">
        {STEPS.map((s, i) => (
          <li key={s.title}><span className="how-num" aria-hidden="true">{i + 1}</span><div><strong>{s.title}</strong><p>{s.body}</p></div></li>
        ))}
      </ol>

      {strategies === null ? (
        <div className="ghost-memo" aria-label="Loading strategies"><span className="g1" /><span className="g2" /><span className="g3" /></div>
      ) : (
        <>
          <div className="strategy-tabs" role="tablist" aria-label="Strategies">
            {strategies.map((s) => (
              <button key={s.id} type="button" role="tab" id={`tab-${s.id}`} aria-selected={s.id === selected}
                aria-controls="strategy-panel" className={s.id === selected ? "is-active" : ""} onClick={() => pick(s.id)}>
                {s.name}
              </button>
            ))}
          </div>

          {current && (
            <section className="strategy-panel" id="strategy-panel" role="tabpanel" aria-labelledby={`tab-${current.id}`} key={current.id}>
              <div className="strategy-main">
                <header className="strategy-intro">
                  <h2>{current.name}</h2>
                  <p className="strategy-desc">{current.description}</p>
                  {SUITS[current.id] && <p className="strategy-suits">{SUITS[current.id]}</p>}
                </header>

                <div className="checklist-card">
                  <div className="checklist-head">
                    <div>
                      <h3>{editing ? "Edit the checklist" : "What a stock needs to fit"}</h3>
                      <p>{editing
                        ? "Write each rule in plain English. Changes apply to memos you write after saving; older memos keep the rules they were graded with."
                        : `A memo checks all ${current.rules.length} rules and reports how many the stock meets.`}</p>
                    </div>
                    {!editing && (
                      <button type="button" className="btn btn-secondary" onClick={startEdit}>
                        <Pencil size={15} aria-hidden="true" /> Edit rules
                      </button>
                    )}
                  </div>

                  {justSaved && !editing && (
                    <p className="saved" role="status"><Check size={16} aria-hidden="true" /> Rules saved. New memos will use them.</p>
                  )}

                  {!editing ? (
                    <ul className="checklist">
                      {current.rules.map((r) => {
                        const src = dataSource(r);
                        return (
                          <li key={r}>
                            <CircleDot size={18} className="checklist-icon" aria-hidden="true" />
                            <div>
                              <p className="checklist-rule">{r}</p>
                              {WHY[r] && <p className="checklist-why">{WHY[r]}</p>}
                            </div>
                            <span className="data-tag" title={`Checked using ${src.label.toLowerCase()} data`}>
                              <src.icon size={13} aria-hidden="true" />{src.label}
                            </span>
                          </li>
                        );
                      })}
                      {current.rules.length === 0 && <li className="checklist-empty">No rules yet. Add some so memos can grade fit.</li>}
                    </ul>
                  ) : (
                    <>
                      <ul className="rule-editor">
                        {rules.map((r, i) => (
                          <li key={i}>
                            <label className="visually-hidden" htmlFor={`rule-${i}`}>Rule {i + 1}</label>
                            <input id={`rule-${i}`} value={r} autoFocus={i === rules.length - 1 && r === ""}
                              placeholder="Describe a rule, such as dividend yield above 3%"
                              onChange={(e) => { const next = [...rules]; next[i] = e.target.value; setRules(next); }} />
                            <button type="button" className="icon-btn" aria-label={`Remove rule ${i + 1}`}
                              onClick={() => setRules(rules.filter((_, j) => j !== i))}>
                              <Trash2 size={16} />
                            </button>
                          </li>
                        ))}
                      </ul>
                      <button type="button" className="btn btn-ghost add-rule" onClick={() => setRules([...rules, ""])}>
                        <Plus size={16} aria-hidden="true" /> Add rule
                      </button>
                      <div className="editor-foot">
                        {dirty && <span className="unsaved">Unsaved changes</span>}
                        <button type="button" className="btn btn-secondary" disabled={saving} onClick={cancelEdit}>Cancel</button>
                        <button type="button" className="btn btn-primary" disabled={!dirty || saving || cleaned.length === 0} onClick={save}>
                          {saving ? "Saving…" : "Save rules"}
                        </button>
                      </div>
                    </>
                  )}
                </div>
              </div>

              <aside className="strategy-side">
                <Link className="btn btn-primary btn-block" to={`/?strategy=${current.id}`}>
                  Research a stock with {current.name} <ArrowRight size={16} aria-hidden="true" />
                </Link>
                <div className="used-card">
                  <h3>Used in your memos</h3>
                  {used.length === 0 ? (
                    <p className="used-empty">No memos use {current.name} yet. Research a stock with it to see how the checklist plays out.</p>
                  ) : (
                    <ul className="used-list">
                      {used.map((m) => (
                        <li key={m.id}>
                          <Link to={`/?memo=${m.id}`}>
                            <span className="used-top"><strong>{m.ticker}</strong>{m.stance && <StanceBadge stance={m.stance} size="sm" />}</span>
                            <span className="used-meta">
                              {m.rules_total ? `${m.rules_met} of ${m.rules_total} rules met` : "Rules not checked"} · {shortDate(m.as_of)}
                            </span>
                            {m.rules_total ? (
                              <span className="used-bar" aria-hidden="true"><span style={{ width: `${(100 * (m.rules_met ?? 0)) / m.rules_total}%` }} /></span>
                            ) : null}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </aside>
            </section>
          )}
        </>
      )}
    </div>
  );
}
