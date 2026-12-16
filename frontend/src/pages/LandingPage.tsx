import { Link } from "react-router-dom";
import { ArrowRight, Cloud, Gauge, ShieldCheck, MapPin } from "lucide-react";

export function LandingPage() {
  return (
    <div>
      <header className="border-b border-line bg-panel/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6">
          <Link to="/" className="flex items-center gap-3">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-ink text-white shadow-sm">
              <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true">
                <path d="M4 18 L12 6 L20 18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                <circle cx="12" cy="15" r="2.2" fill="#1f7a4d" />
              </svg>
            </span>
            <span className="flex flex-col leading-tight">
              <span className="font-display text-lg text-ink">VAYORA</span>
              <span className="text-xs text-muted">Clear Air Window</span>
            </span>
          </Link>
          <Link
            to="/login"
            className="inline-flex items-center gap-2 rounded-md border border-line bg-panel px-4 py-2 text-sm font-medium text-ink shadow-sm transition-colors hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            Sign in
          </Link>
        </div>
      </header>
      <section className="border-b border-line bg-panel">
        <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 sm:py-12">
          <div className="grid gap-8 lg:grid-cols-2 lg:items-center">
            <div className="fade-up">
              <p className="text-xs font-semibold uppercase tracking-[0.2em] text-accent">
                Environmental intelligence for cricket operations
              </p>
              <h1 className="mt-3 font-display text-3xl leading-tight text-ink sm:text-4xl lg:text-5xl">
                Find a comparatively better time and place to practise.
              </h1>
              <p className="mt-4 max-w-lg text-base leading-relaxed text-muted">
                VAYORA Clear Air Window compares cricket grounds and ranks practice
                time windows using available air-quality information. It keeps
                observed CPCB AQI separate from modelled forecasts and explains the
                evidence and limits behind every score.
              </p>
              <div className="mt-6 flex flex-wrap gap-3">
                <Link
                  to="/dashboard"
                  className="inline-flex h-11 items-center gap-2 rounded-md bg-ink px-5 text-sm font-medium text-white shadow-sm transition-colors hover:bg-ink-soft focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                >
                  Open dashboard
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </Link>
                <Link
                  to="/grounds"
                  className="inline-flex h-11 items-center gap-2 rounded-md border border-line bg-panel px-5 text-sm font-medium text-ink shadow-sm transition-colors hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                >
                  Browse grounds
                </Link>
              </div>
            </div>

            <div className="fade-up">
              <div className="rounded-xl border border-line bg-surface p-6 shadow-sm">
                <div className="flex items-center justify-between">
                  <p className="text-sm font-semibold text-ink">Ground intelligence preview</p>
                  <span className="rounded-sm border border-warn/30 bg-warn-soft px-2 py-0.5 text-xs font-medium text-warn">
                    Demo data
                  </span>
                </div>
                <div className="mt-4 grid grid-cols-3 gap-3">
                  {[
                    { label: "Ground A", score: "81.8", tone: "bg-accent" },
                    { label: "Ground B", score: "79.6", tone: "bg-info" },
                    { label: "Ground C", score: "78.9", tone: "bg-muted" },
                  ].map((g) => (
                    <div key={g.label} className="rounded-lg border border-line bg-panel p-3 shadow-sm">
                      <p className="text-xs text-muted">{g.label}</p>
                      <p className="mt-2 text-2xl font-bold tabular text-ink">{g.score}</p>
                      <div className="mt-2 h-1.5 w-full rounded-full bg-surface">
                        <div className={`h-1.5 rounded-full ${g.tone}`} style={{ width: `${(parseFloat(g.score) / 100) * 100}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
                <div className="mt-4 rounded-lg border border-accent/30 bg-accent-soft p-4">
                  <div className="flex items-center justify-between">
                    <p className="text-sm font-semibold text-ink">Best practice window</p>
                    <span className="text-xs font-medium text-accent">19:00 - 22:00 UTC</span>
                  </div>
                  <div className="mt-3 h-2 w-full rounded-full bg-panel">
                    <div className="h-2 w-2/3 rounded-full bg-accent" />
                  </div>
                  <p className="mt-2 text-xs text-muted">
                    Ranked 3-hour window. Forecast-based. Confidence: medium.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-7xl px-4 py-12 sm:px-6">
        <div className="grid gap-6 md:grid-cols-3">
          <div className="rounded-xl border border-line bg-panel p-6">
            <Cloud className="h-5 w-5 text-accent" aria-hidden="true" />
            <h2 className="mt-4 text-lg font-semibold text-ink">Observed vs modelled</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Observed CPCB AQI uses the Indian CPCB scale. Forecasts are regional
              model outputs. The two are never mixed on one scale.
            </p>
          </div>
          <div className="rounded-xl border border-line bg-panel p-6">
            <Gauge className="h-5 w-5 text-accent" aria-hidden="true" />
            <h2 className="mt-4 text-lg font-semibold text-ink">Comparative scores</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Ground scores rank planning suitability. They are not medical safety
              ratings.
            </p>
          </div>
          <div className="rounded-xl border border-line bg-panel p-6">
            <ShieldCheck className="h-5 w-5 text-accent" aria-hidden="true" />
            <h2 className="mt-4 text-lg font-semibold text-ink">Evidence and limits</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Every score carries confidence, source, freshness, and limitations.
            </p>
          </div>
        </div>
      </section>

      <section className="border-t border-line bg-panel">
        <div className="mx-auto max-w-7xl px-4 py-12 sm:px-6">
          <div className="grid gap-8 lg:grid-cols-2">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.2em] text-accent">How it works</p>
              <h2 className="mt-3 font-display text-3xl text-ink">From ground data to a clear practice decision.</h2>
            </div>
            <ol className="space-y-4">
              {[
                { n: "01", t: "Register grounds", d: "Add ground identity, location, and nearest monitoring station." },
                { n: "02", t: "Ingest air quality", d: "Forecasts and observed readings are collected on a schedule." },
                { n: "03", t: "Compare and plan", d: "Rank grounds and practice windows with confidence and limits." },
              ].map((s) => (
                <li key={s.n} className="flex gap-4 rounded-lg border border-line bg-surface p-4">
                  <span className="font-display text-2xl text-accent">{s.n}</span>
                  <div>
                    <p className="text-sm font-semibold text-ink">{s.t}</p>
                    <p className="mt-1 text-sm text-muted">{s.d}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-7xl px-4 py-12 sm:px-6">
        <div className="rounded-xl border border-line bg-surface p-6 sm:p-8">
          <div className="flex items-start gap-3">
            <MapPin className="mt-1 h-5 w-5 text-muted" aria-hidden="true" />
            <div>
              <h2 className="text-lg font-semibold text-ink">Data transparency</h2>
              <p className="mt-2 text-sm leading-relaxed text-muted">
                Forecasts are regional model outputs and may not represent conditions at the exact ground.
                Observed CPCB AQI uses the Indian CPCB scale and is never mixed with forecast concentrations.
                Scores are comparative planning indicators, not medical safety ratings.
                Demo data is clearly labelled and is never presented as live.
              </p>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}