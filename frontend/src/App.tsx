/**
 * Phase 0 scaffold placeholder.
 *
 * This is intentionally NOT the streaming console — that gets built in Phase 2
 * (orchestration view, tool feed, confidence indicators, streaming memo panel).
 * For now this just proves the Vite + React + TS + Tailwind v4 toolchain renders.
 */
function App() {
  return (
    <main className="min-h-full bg-neutral-950 text-neutral-200 flex items-center justify-center p-8">
      <div className="max-w-xl">
        <p className="text-xs font-medium uppercase tracking-[0.2em] text-neutral-500">
          MarketPulse
        </p>
        <h1 className="mt-3 text-3xl font-semibold text-neutral-50">
          Streaming console
        </h1>
        <p className="mt-4 text-sm leading-relaxed text-neutral-400">
          Phase&nbsp;0 scaffold is live. The multi-agent orchestration view,
          live tool feed, confidence indicators, and token-streamed memo panel
          land in Phase&nbsp;2 — wired to the FastAPI SSE backend built in
          Phase&nbsp;1.
        </p>
        <div className="mt-6 inline-flex items-center gap-2 rounded-full border border-neutral-800 bg-neutral-900 px-3 py-1 text-xs text-neutral-400">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
          Vite + React + TypeScript + Tailwind v4
        </div>
      </div>
    </main>
  )
}

export default App
