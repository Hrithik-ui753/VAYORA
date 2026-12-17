import { Component, type ErrorInfo, type ReactNode } from "react";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Log only safe diagnostic details. Do not include tokens, secrets or user data.
    console.error("VAYORA render error", {
      name: error.name,
      message: error.message,
      componentStack: info.componentStack,
    });
  }

  private reset = (): void => {
    this.setState({ hasError: false });
  };

  render(): ReactNode {
    if (!this.state.hasError) return this.props.children;

    return (
      <main className="flex min-h-screen items-center justify-center bg-surface px-6">
        <section
          role="alert"
          className="max-w-md rounded-xl border border-line bg-panel p-8 text-center shadow-sm"
        >
          <p className="text-sm font-semibold uppercase tracking-wide text-accent">VAYORA</p>
          <h1 className="mt-2 text-2xl font-semibold text-ink">Something went wrong</h1>
          <p className="mt-3 text-sm text-muted">
            A page could not be displayed. Your data was not changed.
          </p>
          <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:justify-center">
            <button
              type="button"
              onClick={this.reset}
              className="rounded-lg border border-transparent bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-ink-soft focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              Try again
            </button>
            <a
              href="/dashboard"
              className="rounded-lg border border-line px-4 py-2 text-sm font-medium text-ink hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              Go to dashboard
            </a>
          </div>
        </section>
      </main>
    );
  }
}
