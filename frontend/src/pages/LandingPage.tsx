import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2, CircleHelp, Loader2, XCircle } from "lucide-react";
import Logo from "../components/Logo";
import { STAGES } from "../components/RunProgress";
import StanceBadge from "../components/StanceBadge";
import { useDocumentTitle } from "../hooks/useDocumentTitle";

/* Excerpts from a real Meridian memo: Apple under the Value strategy, Dec 1, 2026. */
const CLAIMS: { text: string; src: string; ok: boolean }[] = [
  { text: "Free cash flow of $136.06B exceeded net income of $132.18B.", src: "Financials", ok: true },
  { text: "The trailing P/E is 39.11x, nearly double the strategy's 20x ceiling.", src: "Financials", ok: true },
  { text: "AAPL closed at $351.20, only 2.0% below its 52-week high.", src: "Price", ok: true },
  { text: "Apple issued about $7.5B of new senior notes on November 9.", src: "Filing", ok: false },
  { text: "Liabilities-to-equity is 2.61x, above the 1.5x limit.", src: "Financials", ok: true },
];

const RULES: { rule: string; met: boolean }[] = [
  { rule: "P/E ratio below 20", met: false },
  { rule: "Positive free cash flow", met: true },
  { rule: "Liabilities-to-equity below 1.5", met: false },
  { rule: "Price 15%+ below its 52-week high", met: false },
];

const STEP_MS = 700;

/** Claims tick from "checking" to a verdict one after another; with reduced motion they start finished. */
function useFactCheck(count: number) {
  const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const [checked, setChecked] = useState(reduced ? count : 0);
  useEffect(() => {
    if (reduced) return;
    const timers = Array.from({ length: count }, (_, i) => window.setTimeout(() => setChecked(i + 1), 900 + i * STEP_MS));
    return () => timers.forEach(clearTimeout);
  }, [count, reduced]);
  return checked;
}

function MemoPreview() {
  const checked = useFactCheck(CLAIMS.length);
  const supported = CLAIMS.slice(0, checked).filter((c) => c.ok).length;
  const done = checked === CLAIMS.length;
  return (
    <figure className="lp-preview" aria-label="Example memo: Apple under the Value strategy">
      <div className="lp-preview-head">
        <div>
          <p className="lp-preview-kicker">Value strategy memo, Dec 1, 2026</p>
          <p className="lp-preview-title"><strong>AAPL</strong> Apple Inc.</p>
        </div>
        <StanceBadge stance="Bearish" size="md" />
      </div>
      <p className="lp-preview-thesis">
        An outstanding business, but not a Value stock by this strategy's rules: the P/E of 39x is roughly double
        the 20x threshold <span className="source source-inline">Financials</span> and the stock sits only 2% below
        its 52-week high <span className="source source-inline">Price</span>.
      </p>
      <div className="lp-check">
        <div className="lp-check-head">
          <span>Fact check</span>
          <span className="lp-check-count" aria-live="polite">{supported} of {checked} supported</span>
        </div>
        <ul>
          {CLAIMS.map((c, i) => {
            const state = i < checked ? (c.ok ? "ok" : "bad") : i === checked ? "checking" : "waiting";
            return (
              <li key={c.text} className={`lp-claim is-${state}`}>
                <span className="lp-claim-icon" aria-hidden="true">
                  {state === "ok" ? <CheckCircle2 size={16} /> : state === "bad" ? <XCircle size={16} />
                    : state === "checking" ? <Loader2 size={16} className="spin" /> : <CircleHelp size={16} />}
                </span>
                <span className="lp-claim-text">{c.text}</span>
                <span className="lp-claim-verdict">
                  {state === "ok" ? "Supported" : state === "bad" ? "Not in source" : state === "checking" ? "Checking" : c.src}
                </span>
              </li>
            );
          })}
        </ul>
        {/* Both captions occupy the same grid cell, so the card is sized for the longer one from the start. */}
        <p className="lp-check-note" aria-live="polite">
          <span className={done ? "is-hidden" : ""} aria-hidden={done}>Checking each claim against the source it cites…</span>
          <span className={done ? "is-done" : "is-hidden"} aria-hidden={!done}>
            Claims the source doesn't back are flagged, not hidden. This memo: 9 of 11 verified.
          </span>
        </p>
      </div>
    </figure>
  );
}

export default function LandingPage() {
  useDocumentTitle("Stock research you can check");
  return (
    <div className="lp">
      <header className="lp-bar">
        <Link to="/" className="lp-brand" aria-label="Meridian home"><Logo /></Link>
        <nav className="lp-bar-actions" aria-label="Account">
          <Link to="/signin" className="lp-signin">Sign in</Link>
          <Link to="/signup" className="btn btn-primary">Create account</Link>
        </nav>
      </header>

      <main>
        <section className="lp-hero">
          <div className="lp-hero-text">
            <h1>Stock research you can check, line by line.</h1>
            <p className="lp-lede">
              Meridian reads a company's prices, SEC filings, financials and news, then writes an analyst-style memo for
              the strategy you follow. Every claim links to its source and is fact-checked before you read it.
            </p>
            <div className="lp-cta">
              <Link to="/signup" className="btn btn-primary lp-btn">Create your account <ArrowRight size={16} aria-hidden="true" /></Link>
              <Link to="/signin" className="btn btn-secondary lp-btn">Sign in</Link>
            </div>
            <p className="lp-fine">For individual investors. Runs on your own machine.</p>
          </div>
          <MemoPreview />
        </section>

        <section className="lp-section" aria-labelledby="lp-how">
          <h2 id="lp-how" className="lp-h2">How a memo is made</h2>
          <p className="lp-sub">Five steps, about a minute, with a live trace while it works.</p>
          <ol className="pipeline">
            {STAGES.map((s, i) => (
              <li key={s.key}><span className="pipeline-num">{i + 1}</span><strong>{s.label}</strong><span>{s.hint}</span></li>
            ))}
          </ol>
        </section>

        <section className="lp-section" aria-labelledby="lp-features">
          <h2 id="lp-features" className="lp-h2">Built so you can disagree with it</h2>
          <div className="lp-features">
            <article className="lp-feature">
              <h3>Every claim has a source</h3>
              <p>Click any tag to read the filing, headline or figure behind a sentence. Claims that fail the check are marked.</p>
              <div className="lp-demo lp-demo-sources">
                <div className="lp-src-claim">
                  <p>Free cash flow of $136B exceeded net income <span className="source source-inline">Financials</span></p>
                  <p className="is-supported"><CheckCircle2 size={14} aria-hidden="true" /> Supported by its source</p>
                </div>
                <div className="lp-src-claim">
                  <p>Apple issued about $7.5B of new notes <span className="source source-inline">Filing</span></p>
                  <p className="is-flagged"><XCircle size={14} aria-hidden="true" /> Not supported by the cited filing</p>
                </div>
              </div>
            </article>
            <article className="lp-feature">
              <h3>Graded against your strategy</h3>
              <p>Value, growth, momentum or dividend: each is a plain-English checklist you can edit.</p>
              <div className="lp-demo">
                <ul className="lp-rules">
                  {RULES.map((r) => (
                    <li key={r.rule} className={r.met ? "is-met" : ""}>
                      {r.met ? <CheckCircle2 size={14} aria-hidden="true" /> : <XCircle size={14} aria-hidden="true" />}
                      <span>{r.rule}</span><em>{r.met ? "Meets" : "Misses"}</em>
                    </li>
                  ))}
                </ul>
                <p className="lp-rules-sum">1 of 4 rules met</p>
              </div>
            </article>
            <article className="lp-feature">
              <h3>Ask follow-up questions</h3>
              <p>Chat with any memo. Answers come only from that memo's sources and say so when the data isn't there.</p>
              <div className="lp-demo lp-demo-chat">
                <p className="lp-q">What would have to change for the verdict to flip?</p>
                <p className="lp-a">Three screens would all need to pass. The P/E would have to fall below 20 from 39x
                  <span className="source source-inline">Financials</span>…</p>
              </div>
            </article>
          </div>
        </section>

        <section className="lp-close">
          <h2>Start with a ticker you already own.</h2>
          <p>Research, not financial advice. Meridian runs on your machine, and your memos stay there.</p>
          <Link to="/signup" className="btn btn-primary lp-btn">Create your account <ArrowRight size={16} aria-hidden="true" /></Link>
        </section>
      </main>

      <footer className="lp-foot">
        <Logo />
        <span>Research, not investment advice.</span>
      </footer>
    </div>
  );
}
