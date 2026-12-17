import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { LogIn, ShieldCheck } from "lucide-react";
import { Card } from "../components/ui/Card";
import { Alert } from "../components/ui/Alert";
import { Input } from "../components/ui/Input";
import { Button } from "../components/ui/Button";
import { useAuth } from "../auth";

export function LoginPage() {
  const auth = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const locationState = location.state as { from?: unknown; reason?: unknown } | null;
  const redirectTo =
    typeof locationState?.from === "string" &&
    locationState.from.startsWith("/") &&
    !locationState.from.startsWith("/login")
      ? locationState.from
      : "/dashboard";
  const sessionExpired = auth.sessionExpired || locationState?.reason === "expired";
  const localMode = !auth.isRequired;
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!auth.isConfigured) {
      setError(
        auth.isRequired
          ? "Authentication is required in this environment but is not configured. Set VITE_COGNITO_USER_POOL_ID and VITE_COGNITO_APP_CLIENT_ID."
          : "Authentication is not configured. Set VITE_COGNITO_USER_POOL_ID and VITE_COGNITO_APP_CLIENT_ID."
      );
      return;
    }
    setSubmitting(true);
    try {
      await auth.signIn(email, password);
      navigate(redirectTo, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="mx-auto max-w-md">
      <Card padding="lg">
        <div className="mb-6 text-center">
          <div className="mx-auto inline-flex h-10 w-10 items-center justify-center rounded-md bg-ink text-white" aria-hidden="true">
            V
          </div>
          <h1 className="mt-3 text-xl font-bold text-ink">Sign in to VAYORA</h1>
          <p className="mt-1 text-sm text-muted">Authentication is handled by Amazon Cognito.</p>
        </div>

        {sessionExpired && (
          <Alert tone="warn" title="Session expired" className="mb-4">
            Your session has expired. Sign in again to continue.
          </Alert>
        )}

        {!auth.isConfigured && (
          <Alert tone={auth.isRequired ? "danger" : "info"} title="Authentication is not configured" className="mb-4">
            {localMode ? (
              <>
                Local mode: authentication is disabled in this development environment. No account is signed in and no
                sign-in is required. Set <code className="break-anywhere">VITE_COGNITO_USER_POOL_ID</code> and{" "}
                <code className="break-anywhere">VITE_COGNITO_APP_CLIENT_ID</code> to enable Cognito sign-in.
              </>
            ) : (
              <>
                Authentication is required in this environment, but Cognito is not configured. Set{" "}
                <code className="break-anywhere">VITE_COGNITO_USER_POOL_ID</code> and{" "}
                <code className="break-anywhere">VITE_COGNITO_APP_CLIENT_ID</code> before accessing protected pages.
              </>
            )}
          </Alert>
        )}

        <form className="space-y-4" onSubmit={onSubmit} noValidate={!auth.isConfigured}>
          <div>
            <label className="mb-1 block text-xs font-medium text-muted" htmlFor="email">
              Email
            </label>
            <Input
              id="email"
              type="email"
              autoComplete="email"
              required={auth.isConfigured}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? "login-error" : undefined}
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-muted" htmlFor="password">
              Password
            </label>
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              required={auth.isConfigured}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? "login-error" : undefined}
            />
          </div>
          <Button type="submit" className="w-full" loading={submitting}>
            <LogIn className="h-4 w-4" aria-hidden="true" />
            {submitting ? "Signing in..." : "Sign in"}
          </Button>
          {error && (
            <p id="login-error" role="alert" className="break-anywhere text-sm text-danger">
              {error}
            </p>
          )}
        </form>
        <p className="mt-4 flex items-start gap-2 text-xs text-muted">
          <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          {auth.isConfigured
            ? "Access tokens are stored in memory only. Sign-in uses USER_PASSWORD_AUTH. If your session expires, sign in again to manage sessions or notifications."
            : localMode
              ? "Local mode: no account is signed in and no authentication token is present. Protected pages are available only because this development environment does not require Cognito."
              : "Authentication is required but not configured, so protected pages remain locked."}
        </p>
        {auth.isAuthenticated && (
          <p role="status" className="mt-2 break-anywhere text-xs text-muted">
            Signed in as {auth.userEmail}.
          </p>
        )}
        {(localMode || auth.isAuthenticated) && (
          <p className="mt-4 text-center text-xs">
            <Link to="/dashboard" className="font-medium text-accent hover:underline">
              Continue to dashboard
            </Link>
          </p>
        )}
      </Card>
    </div>
  );
}
