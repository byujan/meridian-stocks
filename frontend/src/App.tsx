import { lazy, Suspense, useEffect, useState } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation, useSearchParams } from "react-router-dom";
import { Briefcase, FileSearch, LogOut, SlidersHorizontal } from "lucide-react";
import { getJSON, type MemoSummary } from "./api";
import { AuthProvider, useAuth } from "./auth";
import Logo from "./components/Logo";
import StanceBadge from "./components/StanceBadge";
import { MEMOS_CHANGED } from "./hooks/useDocumentTitle";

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
  const [memos, setMemos] = useState<MemoSummary[] | null>(null);
  const [params] = useSearchParams();
  const { pathname } = useLocation();
  const active = pathname === "/" ? params.get("memo") : null;

  useEffect(() => {
    const load = () => getJSON<MemoSummary[]>("/api/memos").then(setMemos).catch(() => setMemos([]));
    load();
    window.addEventListener(MEMOS_CHANGED, load);
    return () => window.removeEventListener(MEMOS_CHANGED, load);
  }, []);

  return (
    <div className="recent">
      <h2 className="rail-heading">Recent memos</h2>
      {memos === null ? (
        <div className="recent-skeleton" aria-hidden="true"><span /><span /><span /></div>
      ) : memos.length === 0 ? (
        <p className="rail-empty">Memos you run appear here.</p>
      ) : (
        <ul>
          {memos.slice(0, 12).map((m) => (
            <li key={m.id}>
              <Link to={`/?memo=${m.id}`} className={m.id === active ? "recent-item active" : "recent-item"}>
                <span className="recent-top">
                  <strong>{m.ticker}</strong>
                  <StanceBadge stance={m.stance} size="sm" />
                </span>
                <span className="recent-meta">{m.strategy_id} strategy, {formatDate(m.as_of)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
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
