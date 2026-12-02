import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { Eye, EyeOff, Loader2 } from "lucide-react";
import { useAuth } from "../auth";
import Logo from "../components/Logo";
import { useDocumentTitle } from "../hooks/useDocumentTitle";

const USERNAME = /^[A-Za-z0-9_.-]{3,32}$/;

/** Only same-app paths are allowed as a post-sign-in destination. */
function safeNext(next: string | null) {
  return next && next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/signin") && !next.startsWith("/signup") ? next : "/";
}

export default function AuthPage({ mode }: { mode: "signin" | "signup" }) {
  const { user, signIn, signUp, signupAllowed, hasUsers } = useAuth();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const next = safeNext(params.get("next"));
  const creating = mode === "signup" || !hasUsers;
  useDocumentTitle(creating ? "Create account" : "Sign in");

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [touched, setTouched] = useState(false);

  if (user) return <Navigate to={next} replace />;

  const nameError = creating && touched && username && !USERNAME.test(username)
    ? "Use 3–32 letters, numbers, dots, dashes or underscores." : "";
  const pwError = creating && touched && password && password.length < 8 ? "Use at least 8 characters." : "";

  async function submit(e: FormEvent) {
    e.preventDefault();
    setTouched(true); setError("");
    if (!username.trim() || !password) { setError("Enter a username and password."); return; }
    if (creating && (!USERNAME.test(username) || password.length < 8)) return;
    setBusy(true);
    try {
      await (creating ? signUp : signIn)(username.trim(), password);
      navigate(next, { replace: true });
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setError(/failed to fetch|networkerror/i.test(msg) ? "Can't reach the Meridian server. Is the backend running?" : msg);
    } finally {
      setBusy(false);
    }
  }

  const blocked = creating && !signupAllowed;
  const query = params.get("next") ? `?next=${encodeURIComponent(next)}` : "";

  return (
    <div className="auth">
      <section className="auth-aside" aria-hidden="true">
        <Link to="/" className="auth-logo"><Logo /></Link>
        <div>
          <p className="auth-quote">Every claim in a Meridian memo links to its source and is fact-checked before you read it.</p>
          <p className="auth-quote-sub">Stock research for individual investors, running on your own machine.</p>
        </div>
      </section>

      <main className="auth-main">
        <div className="auth-card">
          <Link to="/" className="auth-logo-mobile" aria-label="Meridian home"><Logo /></Link>
          <h1>{creating ? (hasUsers ? "Create your account" : "Set up Meridian") : "Sign in"}</h1>
          <p className="auth-lede">
            {creating
              ? hasUsers ? "Your memos, chats and holdings stay private to your account."
                : "Create the first account. Any memos and holdings already saved on this machine will be added to it."
              : "Welcome back. Sign in to see your memos and portfolio."}
          </p>

          {blocked ? (
            <div className="alert alert-info" role="note"><p>New accounts are turned off on this server. Ask whoever runs it to create one for you.</p></div>
          ) : (
            <form onSubmit={submit} noValidate className="auth-form">
              <label className="field">
                <span className="field-label">Username</span>
                <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus
                  autoCapitalize="none" spellCheck={false} aria-invalid={!!nameError} aria-describedby={nameError ? "name-err" : undefined} />
                {nameError && <span className="field-error" id="name-err">{nameError}</span>}
              </label>
              <label className="field">
                <span className="field-label">Password</span>
                <span className="password-wrap">
                  <input type={show ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)}
                    autoComplete={creating ? "new-password" : "current-password"} aria-invalid={!!pwError}
                    aria-describedby={creating ? "pw-help" : undefined} />
                  <button type="button" className="icon-btn" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"}>
                    {show ? <EyeOff size={16} /> : <Eye size={16} />}
                  </button>
                </span>
                {creating && <span className={pwError ? "field-error" : "field-help"} id="pw-help">{pwError || "At least 8 characters."}</span>}
              </label>
              {error && <p className="auth-error" role="alert">{error}</p>}
              <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
                {busy && <Loader2 size={16} className="spin" aria-hidden="true" />}
                {creating ? "Create account" : "Sign in"}
              </button>
            </form>
          )}

          {hasUsers && (
            <p className="auth-switch">
              {creating
                ? <>Already have an account? <Link to={`/signin${query}`}>Sign in</Link></>
                : signupAllowed ? <>New to Meridian? <Link to={`/signup${query}`}>Create an account</Link></> : null}
            </p>
          )}
        </div>
        <p className="auth-foot">Research, not financial advice.</p>
      </main>
    </div>
  );
}
