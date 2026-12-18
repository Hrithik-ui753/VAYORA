/* oxlint-disable */
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Info, ShieldCheck } from "lucide-react";
import { Card, CardHeader } from "../components/ui/Card";
import { Input } from "../components/ui/Input";
import { Select } from "../components/ui/Select";
import { Button } from "../components/ui/Button";
import { Badge } from "../components/ui/Badge";
import { Alert } from "../components/ui/Alert";
import { LoadingState } from "../components/ui/LoadingState";
import { EmptyState } from "../components/ui/EmptyState";
import { fetchGrounds, subscribeNotifications, unsubscribeNotifications } from "../api";
import { ApiClientError } from "../api/client";
import { useAuth } from "../auth";
import { useAsync } from "../hooks/useAsync";
import { formatNumber } from "../utils/format";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function NotificationsPage() {
  const auth = useAuth();
  const groundsState = useAsync(() => fetchGrounds(), []);
  const grounds = groundsState.data?.data.grounds ?? [];
  const [groundId, setGroundId] = useState("");
  const effectiveGroundId = groundId || grounds[0]?.ground_id || "";
  const selectedGround = grounds.find((g) => g.ground_id === effectiveGroundId) ?? null;

  const [email, setEmail] = useState(auth.userEmail ?? "");
  const [emailInvalid, setEmailInvalid] = useState(false);
  const [submittedEmailDraft, setSubmittedEmailDraft] = useState<string | null>(null);
  const emailTouchedRef = useRef(false);
  const [threshold, setThreshold] = useState("10");
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<Awaited<ReturnType<typeof subscribeNotifications>>["data"] | null>(null);
  // Show the confirmed recipient after a submit, but switch back to the live
  // draft immediately when the user edits the email again.
  const displayEmail = result && submittedEmailDraft === email.trim() ? result.email : email.trim() || "—";
  const [error, setError] = useState<string | null>(null);
  const [confirmUnsubscribe, setConfirmUnsubscribe] = useState(false);
  const [unsubscribing, setUnsubscribing] = useState(false);
  const [unsubscribeError, setUnsubscribeError] = useState<string | null>(null);
  const [unsubscribeMessage, setUnsubscribeMessage] = useState<string | null>(null);
  const [subscribeMessage, setSubscribeMessage] = useState<string | null>(null);

  const authState =
    !auth.isConfigured ? "Auth disabled (local mode)" : auth.isAuthenticated ? "Signed in" : "Sign in required";

  // Load the signed-in email when auth resolves, unless the user already edited the field.
  useEffect(() => {
    const signedInEmail = auth.userEmail ?? "";
    if (!signedInEmail || emailTouchedRef.current) return;
    setEmail((previous) => (previous.trim() ? previous : signedInEmail));
  }, [auth.userEmail]);

  // Reconcile the draft from the live input so browser autofill (which may not
  // emit a React change event) is reflected in the review summary immediately.
  function reconcileEmail(value: string) {
    emailTouchedRef.current = true;
    setEmail((previous) => (previous === value ? previous : value));
    if (emailInvalid && EMAIL_PATTERN.test(value.trim())) setEmailInvalid(false);
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setResult(null);
    setSubscribeMessage(null);
    setUnsubscribeMessage(null);
    setUnsubscribeError(null);
    setEmailInvalid(false);

    const t = Number(threshold);
    if (!effectiveGroundId) {
      setError("Select a ground.");
      return;
    }
    if (!email.trim()) {
      setEmailInvalid(true);
      setError("Email is required.");
      return;
    }
    if (!EMAIL_PATTERN.test(email.trim())) {
      setEmailInvalid(true);
      setError("Enter a valid email address.");
      return;
    }
    if (!Number.isFinite(t) || t < 1 || t > 100) {
      setError("Score threshold must be between 1 and 100.");
      return;
    }

    setSubmittedEmailDraft(email.trim());
    setSubmitting(true);
    try {
      const res = await subscribeNotifications({
        ground_id: effectiveGroundId,
        email: email.trim(),
        score_change_threshold: t,
      });
      setResult(res.data);
      setSubscribeMessage("Subscription request accepted and saved.");
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.status === 401) setError("Authentication required. Sign in to manage notifications.");
        else if (err.status === 403) setError("Permission denied. You cannot manage another user's notifications.");
        else setError(err.message);
      } else {
        setError(err instanceof Error ? err.message : "Request failed.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function onUnsubscribe() {
    if (!result) return;
    setSubscribeMessage(null);
    setUnsubscribeError(null);
    setUnsubscribeMessage(null);
    setUnsubscribing(true);
    try {
      const res = await unsubscribeNotifications(result.ground_id);
      setResult(res.data);
      setConfirmUnsubscribe(false);
      setUnsubscribeMessage("Unsubscribed. This preference will not receive further alerts.");
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.status === 401) setUnsubscribeError("Authentication required. Sign in to manage notifications.");
        else if (err.status === 403) setUnsubscribeError("Permission denied. You cannot manage another user's notifications.");
        else setUnsubscribeError(err.message);
      } else {
        setUnsubscribeError(err instanceof Error ? err.message : "Unsubscribe failed.");
      }
    } finally {
      setUnsubscribing(false);
    }
  }

  if (groundsState.loading) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Notifications</h1>
        <LoadingState message="Loading grounds..." />
      </div>
    );
  }

  if (groundsState.error) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Notifications</h1>
        <EmptyState
          headingLevel={2}
          title="Unable to load grounds"
          description={groundsState.error.message}
          icon={<ShieldCheck className="h-8 w-8" aria-hidden="true" />}
          action={
            <Button type="button" variant="secondary" onClick={groundsState.reload}>
              Retry grounds
            </Button>
          }
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl text-ink">Notifications</h1>
          <p className="mt-1 text-sm text-muted">
            Manage score-change alerts for a ground. Alerts are comparative planning updates, not medical safety notices.
          </p>
        </div>
        <Badge tone={auth.isConfigured ? (auth.isAuthenticated ? "success" : "warn") : "neutral"}>{authState}</Badge>
      </div>

      {auth.isConfigured && !auth.isAuthenticated && (
        <Alert tone="info" title="Sign in required">
          <span>
            Sign in to manage alerts for your own subscriptions.{" "}
            <Link to="/login" className="font-medium underline">Go to sign in</Link>
          </span>
        </Alert>
      )}

      <Card className="min-w-0">
        <CardHeader title="Notification setup" description="Choose a ground, email address, and score-change threshold." />
        <form className="space-y-4" onSubmit={onSubmit} noValidate>
          <div>
            <label className="mb-1 block text-xs font-medium text-muted" htmlFor="groundId">
              Ground
            </label>
            <Select
              id="groundId"
              value={effectiveGroundId}
              onChange={(e) => setGroundId(e.target.value)}
              className="w-full"
              aria-label="Select ground"
            >
              {grounds.map((g) => (
                <option key={g.ground_id} value={g.ground_id}>
                  {g.ground_name} — {g.city}
                </option>
              ))}
            </Select>
            {grounds.length === 0 && <p className="mt-1 text-xs text-muted">No grounds are registered.</p>}
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-muted" htmlFor="email">
              Email
            </label>
            <Input
              id="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => reconcileEmail(e.target.value)}
              onInput={(e) => reconcileEmail(e.currentTarget.value)}
              onBlur={(e) => reconcileEmail(e.currentTarget.value)}
              placeholder="you@example.com"
              aria-invalid={emailInvalid}
            />
            <p className="mt-1 text-xs text-muted">
              {auth.isConfigured && auth.isAuthenticated
                ? "You manage your own subscription. The recipient email must confirm the SNS email subscription before alerts are delivered; administrators can manage other recipients."
                : "The backend validates the email address."}
            </p>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-muted" htmlFor="threshold">
              Score-change threshold (1-100)
            </label>
            <Input
              id="threshold"
              type="number"
              min={1}
              max={100}
              step={1}
              required
              value={threshold}
              onChange={(e) => setThreshold(e.target.value)}
            />
            <p className="mt-1 text-xs text-muted">
              An alert is sent only when the Ground Intelligence Score moves by at least this many points or the planning status changes.
            </p>
          </div>

          <Card className="min-w-0 bg-surface">
            <CardHeader title="Review settings" description="Confirm the subscription request before submitting." />
            <dl className="grid gap-2 sm:grid-cols-2 text-sm">
              <div className="min-w-0">
                <dt className="text-xs font-medium uppercase tracking-wide text-muted">Ground</dt>
                <dd className="mt-1 break-anywhere text-ink">{selectedGround ? `${selectedGround.ground_name} (${selectedGround.ground_id})` : "—"}</dd>
              </div>
              <div className="min-w-0">
                <dt className="text-xs font-medium uppercase tracking-wide text-muted">Email</dt>
                <dd className="mt-1 break-anywhere text-ink">{displayEmail}</dd>
              </div>
              <div className="min-w-0">
                <dt className="text-xs font-medium uppercase tracking-wide text-muted">Threshold</dt>
                <dd className="mt-1 break-anywhere text-ink">{Number.isFinite(Number(threshold)) ? `${threshold} points` : "—"}</dd>
              </div>
              <div className="min-w-0">
                <dt className="text-xs font-medium uppercase tracking-wide text-muted">Auth state</dt>
                <dd className="mt-1 break-anywhere text-ink">{authState}</dd>
              </div>
            </dl>
          </Card>

          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" loading={submitting} disabled={grounds.length === 0}>
              {submitting ? "Saving..." : "Save preference"}
            </Button>
          </div>

          {error && (
            <div role="alert" className="space-y-1 text-sm text-danger">
              <p>{error}</p>
              {error.startsWith("Authentication required") && (
                <Link to="/login" className="inline-block font-medium text-accent hover:underline">
                  Sign in again
                </Link>
              )}
            </div>
          )}

          <p className="flex items-start gap-2 text-xs text-muted">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            The first evaluation records a baseline without sending an alert. Later alerts are sent only for a material change and respect the cooldown.
          </p>
        </form>
      </Card>

      {result ? (
        <Card>
          <CardHeader title="Subscription response" description="What the backend confirmed." />
          {subscribeMessage && (
            <p role="status" aria-live="polite" className="mb-3 text-sm text-accent">
              {subscribeMessage}
            </p>
          )}
          <dl className="grid gap-3 sm:grid-cols-2 text-sm">
            <div className="min-w-0">
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">Request status</dt>
              <dd className="mt-1 text-ink">Accepted</dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">Application subscription</dt>
              <dd className="mt-1 text-ink">{result.active ? "Active" : "Inactive"}</dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">Lifecycle state</dt>
              <dd className="mt-1 text-ink">
                {result.lifecycle_state ?? (result.active ? "ACTIVE" : "INACTIVE")}
              </dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">Subscription ID</dt>
              <dd className="mt-1 break-anywhere text-ink">{result.subscription_id}</dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">Ground</dt>
              <dd className="mt-1 break-anywhere text-ink">{result.ground_id}</dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">Email</dt>
              <dd className="mt-1 break-anywhere text-ink">{result.email}</dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">Threshold</dt>
              <dd className="mt-1 text-ink">{formatNumber(result.score_change_threshold, 0)} points</dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">SNS email confirmation</dt>
              <dd className="mt-1 text-ink">
                {result.sns_subscription_arn
                  ? "Delivery registration created; recipient confirmation is still required"
                  : "Not registered or unavailable"}
              </dd>
            </div>
            <div className="min-w-0">
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">Email delivery</dt>
              <dd className="mt-1 text-ink">Not confirmed by this response</dd>
            </div>
          </dl>
          <div className="mt-4 rounded-md border border-line bg-surface p-3 text-xs text-muted">
            <p>
              The API accepted and saved the preference. SNS email subscriptions may require confirmation by the recipient before delivery starts.
              The response does not prove that an email was delivered.
            </p>
            {result.sns_subscription_arn && (
              <p className="mt-2">Delivery ARN is present, but it is not proof of recipient confirmation or delivery.</p>
            )}
            {result.lifecycle_state === "PENDING_CONFIRMATION" && (
              <p className="mt-2">SNS email confirmation is pending. No alerts are delivered until the recipient confirms.</p>
            )}
            {result.lifecycle_state === "CLEANUP_REQUIRED" && (
              <p className="mt-2">Cleanup is required. An SNS subscription may still exist and needs reconciliation before delivery stops.</p>
            )}
            {result.lifecycle_state === "UNSUBSCRIBING" && (
              <p className="mt-2">Unsubscribe is pending. Delivery is paused and the request can be retried.</p>
            )}
            {result.lifecycle_state === "REGISTRATION_FAILED" && (
              <p className="mt-2">Delivery registration failed. Resubmit the preference to retry.</p>
            )}
          </div>
          {unsubscribeMessage && (
            <p role="status" aria-live="polite" className="mt-4 text-sm text-accent">
              {unsubscribeMessage}
            </p>
          )}
          {unsubscribeError && (
            <p role="alert" className="mt-4 text-sm text-danger">
              {unsubscribeError}
            </p>
          )}
          {result.can_unsubscribe && result.lifecycle_state !== "INACTIVE" && (
            <div className="mt-4 space-y-3 border-t border-line pt-4">
              {!confirmUnsubscribe ? (
                <Button
                  type="button"
                  variant="secondary"
                  className="border-danger text-danger hover:bg-danger/5"
                  onClick={() => setConfirmUnsubscribe(true)}
                >
                  Unsubscribe
                </Button>
              ) : (
                <div className="rounded-md border border-danger/40 bg-danger/5 p-3">
                  <p className="text-sm text-ink">
                    Confirm unsubscribe for this ground. Alerts will stop after the SNS subscription is removed.
                  </p>
                  <div className="mt-3 flex flex-wrap gap-3">
                    <Button type="button" variant="danger" loading={unsubscribing} onClick={() => void onUnsubscribe()}>
                      {unsubscribing ? "Unsubscribing..." : "Confirm unsubscribe"}
                    </Button>
                    <Button type="button" variant="secondary" disabled={unsubscribing} onClick={() => setConfirmUnsubscribe(false)}>
                      Cancel
                    </Button>
                  </div>
                </div>
              )}
            </div>
          )}
        </Card>
      ) : (
        <Card>
          <CardHeader title="Subscription state" description="Saved preferences are not listed by the API." />
          <p className="text-sm text-muted">
            No subscription response is loaded yet. The backend does not expose an endpoint to list saved preferences, so this page cannot show prior subscriptions or a fake history.
          </p>
        </Card>
      )}

      <Card>
        <CardHeader title="Notification transparency" description="How alerts work." />
        <ul className="space-y-2 text-sm text-muted">
          <li>A score-change alert means the Ground Intelligence Score moved by at least the configured threshold or the planning status changed.</li>
          <li>The threshold is a point change in the comparative Ground Intelligence Score, not a medical safety limit.</li>
          <li>Alerts may not be sent when the change is smaller than the threshold, when no material change occurred, during the cooldown, or when the alert signature is a duplicate.</li>
          <li>The first evaluation records a baseline and sends no alert.</li>
          <li>Forecast-only or unavailable data affects alert interpretation because the score and planning status depend on available data.</li>
          <li>SNS email subscriptions may require recipient confirmation before delivery starts.</li>
          <li>The Ground Intelligence Score is a comparative planning indicator, not a medical safety rating.</li>
        </ul>
      </Card>
    </div>
  );
}