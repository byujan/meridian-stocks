import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { getJSON, postJSON, UNAUTHORIZED, type User } from "./api";

interface AuthState {
  /** undefined while checking the session, null when signed out. */
  user: User | null | undefined;
  signupAllowed: boolean;
  hasUsers: boolean;
  signIn: (username: string, password: string) => Promise<void>;
  signUp: (username: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [status, setStatus] = useState({ signup_allowed: true, has_users: true });

  const refreshStatus = useCallback(
    () => getJSON<{ signup_allowed: boolean; has_users: boolean }>("/api/auth/status").then(setStatus).catch(() => {}), []);

  useEffect(() => {
    getJSON<User>("/api/auth/me").then(setUser).catch(() => setUser(null));
    refreshStatus();
    const onUnauthorized = () => setUser(null);
    window.addEventListener(UNAUTHORIZED, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED, onUnauthorized);
  }, [refreshStatus]);

  const signIn = useCallback(async (username: string, password: string) => {
    setUser(await postJSON<User>("/api/auth/login", { username, password }));
  }, []);
  const signUp = useCallback(async (username: string, password: string) => {
    setUser(await postJSON<User>("/api/auth/register", { username, password }));
    refreshStatus();
  }, [refreshStatus]);
  const signOut = useCallback(async () => {
    await postJSON("/api/auth/logout").catch(() => {});
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider value={{ user, signupAllowed: status.signup_allowed, hasUsers: status.has_users, signIn, signUp, signOut }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
