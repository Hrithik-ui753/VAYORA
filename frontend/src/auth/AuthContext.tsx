/* oxlint-disable */
import { createContext, useCallback, useContext, useMemo, useState } from "react";
import { clearTokens, getAccessToken, signIn as cognitoSignIn } from "./cognito";
import { isAuthConfigured } from "./config";
import { setTokenGetter } from "../api/client";

// Register the in-memory token getter before any child effect or event handler runs.
setTokenGetter(getAccessToken);

interface AuthState {
  isAuthenticated: boolean;
  isConfigured: boolean;
  userEmail: string | null;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [isAuthenticated, setIsAuthenticated] = useState(() => getAccessToken() !== null);
  const [userEmail, setUserEmail] = useState<string | null>(null);

  const signIn = useCallback(async (email: string, password: string) => {
    await cognitoSignIn(email, password);
    setIsAuthenticated(true);
    setUserEmail(email);
  }, []);

  const signOut = useCallback(() => {
    clearTokens();
    setIsAuthenticated(false);
    setUserEmail(null);
  }, []);

  const value = useMemo<AuthState>(
    () => ({
      isAuthenticated,
      isConfigured: isAuthConfigured(),
      userEmail,
      signIn,
      signOut,
    }),
    [isAuthenticated, userEmail, signIn, signOut]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}