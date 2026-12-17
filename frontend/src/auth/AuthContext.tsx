/* oxlint-disable */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { clearTokens, getAccessToken, signIn as cognitoSignIn } from "./cognito";
import { isAuthConfigured, isAuthRequired } from "./config";
import { setTokenGetter, setUnauthorizedHandler } from "../api/client";

// Register the in-memory token getter before any child effect or event handler runs.
setTokenGetter(getAccessToken);

// Route-level unauthorized handling to the mounted AuthProvider. The default
// safely clears tokens even when an API call happens outside a provider.
const unauthorizedHandlerRef: { current: () => void } = {
  current: () => clearTokens(),
};
setUnauthorizedHandler(() => unauthorizedHandlerRef.current());

interface AuthState {
  isAuthenticated: boolean;
  isConfigured: boolean;
  isRequired: boolean;
  sessionExpired: boolean;
  sessionKey: number;
  userEmail: string | null;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [isAuthenticated, setIsAuthenticated] = useState(() => getAccessToken() !== null);
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [sessionKey, setSessionKey] = useState(0);
  const isRequired = isAuthRequired();
  const isConfigured = isAuthConfigured();

  const expireSession = useCallback(() => {
    clearTokens();
    setIsAuthenticated(false);
    setUserEmail(null);
    setSessionExpired(true);
    setSessionKey((key) => key + 1);
  }, []);

  const signIn = useCallback(async (email: string, password: string) => {
    await cognitoSignIn(email, password);
    setIsAuthenticated(true);
    setUserEmail(email);
    setSessionExpired(false);
    setSessionKey((key) => key + 1);
  }, []);

  const signOut = useCallback(() => {
    clearTokens();
    setIsAuthenticated(false);
    setUserEmail(null);
    setSessionExpired(false);
    setSessionKey((key) => key + 1);
  }, []);

  // Keep the API 401 handler pointed at the active provider's cleanup.
  // Assign in render and effect setup so StrictMode's cleanup/setup cycle
  // restores the session-expiring handler after its simulated unmount.
  unauthorizedHandlerRef.current = expireSession;
  useEffect(() => {
    unauthorizedHandlerRef.current = expireSession;
    return () => {
      unauthorizedHandlerRef.current = () => clearTokens();
    };
  }, [expireSession]);

  // Proactively detect token expiry while the app is open. getAccessToken()
  // returns null once the in-memory expiry has passed.
  useEffect(() => {
    if (!isAuthenticated) return;
    const check = () => {
      if (!getAccessToken()) expireSession();
    };
    const interval = window.setInterval(check, 15000);
    const onFocus = () => check();
    const onVisibility = () => {
      if (document.visibilityState === "visible") check();
    };
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [isAuthenticated, expireSession]);

  const value = useMemo<AuthState>(
    () => ({
      isAuthenticated,
      isConfigured,
      isRequired,
      sessionExpired,
      sessionKey,
      userEmail,
      signIn,
      signOut,
    }),
    [isAuthenticated, isConfigured, isRequired, sessionExpired, sessionKey, userEmail, signIn, signOut]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
