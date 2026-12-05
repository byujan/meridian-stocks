import { lazy, Suspense, useEffect } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation, useSearchParams } from "react-router-dom";
import { AlertTriangle, Briefcase, CheckCircle2, FileSearch, Loader2, LogOut, SlidersHorizontal } from "lucide-react";
import { AuthProvider, useAuth } from "./auth";
import Logo from "./components/Logo";
import StanceBadge from "./components/StanceBadge";
import StanceMix from "./components/StanceMix";
import { tickerList, useRecent } from "./hooks/useRecent";
import { clearRuns, dismissRun, stageLabel, syncRuns, useRuns, type RunState } from "./runs";

const ResearchPage = lazy(() => import("./pages/ResearchPage"));
const PortfolioPage = lazy(() => import("./pages/PortfolioPage"));
const StrategiesPage = lazy(() => import("./pages/StrategiesPage"));
const AuthPage = lazy(() => import("./pages/AuthPage"));
const LandingPage = lazy(() => import("./pages/LandingPage"));

const NAV = [
  { to: "/", label: "Research", icon: FileSearch, end: true },
  { to: "/portfolio", label: "Portfolio", icon: Briefcase, end: false },
  { to: "/strategies", label: "Strategies", icon: SlidersHorizontal, end: false },
];

function formatDate(iso: string) {
  return new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

function RecentMemos() {
  const items = useRecent();
  const [params] = useSearchParams();
  const { pathname } = useLocation();
  const activeMemo = pathname === "/" ? params.get("memo") : null;
  const activeReview = pathname === "/portfolio" ? params.get("run") : null;

  const memos = items?.filter((it) => it.kind === "memo") ?? [];
  const reviews = items?.filter((it) => it.kind === "review") ?? [];
  const skeleton = <div className="recent-skeleton" aria-hidden="true"><span /><span /><span /></div>;

  return (
    <div className="recent">
      <section aria-labelledby="rail-memos">
        <h2 className="rail-heading" id="rail-memos">Recent memos</h2>
        {items === null ? skeleton : memos.length === 0 ? (
          <p className="rail-empty">Memos you research appear here.</p>
        ) : (
          <ul>
            {memos.slice(0, 8).map((it) => it.kind === "memo" && (
              <li key={it.memo.id}>
                <Link to={`/?memo=${it.memo.id}`} className={it.memo.id === activeMemo ? "recent-item active" : "recent-item"}>
                  <span className="recent-top">
                    <strong>{it.memo.ticker}</strong>
                    <StanceBadge stance={it.memo.stance} size="sm" />
                  </span>
                  <span className="recent-meta">{it.memo.strategy_id} strategy, {formatDate(it.memo.as_of)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="rail-reviews">
        <h2 className="rail-heading" id="rail-reviews">Recent portfolio reviews</h2>
        {items === null ? skeleton : reviews.length === 0 ? (
          <p className="rail-empty">Reviews you run on the Portfolio page appear here.</p>
        ) : (
          <ul>
            {reviews.slice(0, 5).map((it) => it.kind === "review" && (
              <li key={it.runId}>
                <Link to={`/portfolio?run=${it.runId}`} className={it.runId === activeReview ? "recent-item recent-review active" : "recent-item recent-review"}>
                  <span className="recent-top">
                    <strong>{tickerList(it.tickers, 3)}</strong>
                    <span className="recent-count" title={`${it.tickers.length} holdings`}>{it.tickers.length}</span>
                  </span>
                  <StanceMix counts={it.counts} />
                  <span className="recent-meta">{it.strategyId} strategy, {new Date(it.createdAt).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function runLine(r: RunState): { to: string; title: string; detail: string } {
  if (r.kind === "portfolio") {
    const total = r.params.tickers?.length ?? 0;
    const done = r.events.filter((e) => e.type === "portfolio_row").length;
    return { to: "/portfolio", title: "Portfolio", detail: r.status === "running" ? `${done} of ${total} researched` : r.status === "done" ? "Results ready" : "Run failed" };
  }
  const memo = r.events.find((e) => e.type === "memo");
  const last = [...r.events].reverse().find((e) => e.type === "step");
  return {
    to: memo ? `/?memo=${memo.memo_id}` : `/?run=${r.id}`,
    title: r.params.ticker ?? "Research",
    detail: r.status === "running" ? stageLabel(last?.type === "step" ? last.step : undefined) : memo ? "Memo ready" : "Run failed",
  };
}

/** Runs keep going while you browse; this lists them on every page. */
function RunsInRail() {
  const runs = useRuns().filter((r) => r.status === "running" || r.kind === "research");
  if (runs.length === 0) return null;
  return (
    <div className="rail-runs" aria-live="polite">
      <h2 className="rail-heading">{runs.some((r) => r.status === "running") ? "Working on" : "Finished"}</h2>
      <ul>
        {runs.map((r) => {
          const { to, title, detail } = runLine(r);
          const Icon = r.status === "running" ? Loader2 : r.status === "done" ? CheckCircle2 : AlertTriangle;
          return (
            <li key={r.id}>
              <Link to={to} className={`run-item is-${r.status}`} onClick={() => { if (r.status !== "running" && r.kind === "research") dismissRun(r.id); }}>
                <Icon size={15} className={r.status === "running" ? "spin" : undefined} aria-hidden="true" />
                <span><strong>{title}</strong><span className="run-detail">{detail}</span></span>
              </Link>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

const Loading = () => <div className="page-loading" role="status"><span className="visually-hidden">Loading</span></div>;

export default function App() {
  return <AuthProvider><Gate /></AuthProvider>;
}

/** Sign-in screens are always reachable; everything else needs a signed-in user. */
function Gate() {
  const { user } = useAuth();
  const { pathname, search } = useLocation();
  if (user === undefined) return <Loading />;
  if (pathname === "/signin" || pathname === "/signup") {
    return <Suspense fallback={<Loading />}><AuthPage mode={pathname === "/signup" ? "signup" : "signin"} /></Suspense>;
  }
  if (!user && pathname === "/" && !search) return <Suspense fallback={<Loading />}><LandingPage /></Suspense>;
  if (!user) {
    const next = pathname + search;
    return <Navigate to={next === "/" ? "/signin" : `/signin?next=${encodeURIComponent(next)}`} replace />;
  }
  return <Shell />;
}

function Account() {
  const { user, signOut } = useAuth();
  if (!user) return null;
  return (
    <div className="account">
      <span className="account-avatar" aria-hidden="true">{user.username.slice(0, 1).toUpperCase()}</span>
      <span className="account-name" title={user.username}>{user.username}</span>
      <button type="button" className="account-out" onClick={() => void signOut()} aria-label="Sign out" title="Sign out">
        <LogOut size={16} />
      </button>
    </div>
  );
}

function Shell() {
  const { pathname } = useLocation();
  useEffect(() => { void syncRuns(); return clearRuns; }, []);
  return (
    <div className="shell">
      <a href="#main" className="skip-link">Skip to content</a>
      <aside className="rail">
        <Link to="/" className="rail-brand" aria-label="Meridian home"><Logo /></Link>
        <nav aria-label="Main">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} className="rail-link">
              <Icon size={18} strokeWidth={1.75} aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <RunsInRail />
        <RecentMemos />
        <div className="rail-foot">
          <Account />
          <p>Research, not financial advice.</p>
        </div>
      </aside>
      <main id="main" className="content">
        <Suspense fallback={<Loading />}>
          <div className="route" key={pathname}>
          <Routes>
            <Route path="/" element={<ResearchPage />} />
            <Route path="/portfolio" element={<PortfolioPage />} />
            <Route path="/strategies" element={<StrategiesPage />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
          </div>
        </Suspense>
      </main>
    </div>
  );
}

function NotFound() {
  return (
    <div className="page">
      <section className="not-found">
        <h1>Page not found</h1>
        <p>That address doesn't match a page in Meridian.</p>
        <Link className="btn btn-primary" to="/">Go to research</Link>
      </section>
    </div>
  );
}
