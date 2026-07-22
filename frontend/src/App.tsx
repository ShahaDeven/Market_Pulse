import { ApprovalCard } from './components/ApprovalCard'
import { MemoPanel } from './components/MemoPanel'
import { Orchestration } from './components/Orchestration'
import { QueryBar } from './components/QueryBar'
import { StatusPill } from './components/StatusPill'
import { ToolFeed } from './components/ToolFeed'
import { useRun } from './hooks/useRun'
import type { RunPhase } from './hooks/useRun'

function App() {
  const { state, start, resume } = useRun()
  const busy = state.phase === 'creating' || state.phase === 'streaming'

  return (
    <div className="mx-auto flex min-h-full max-w-6xl flex-col px-6 py-8">
      <Header threadId={state.threadId} phase={state.phase} />

      <div className="mt-8">
        <QueryBar onRun={start} busy={busy} />
      </div>

      {state.phase === 'error' && state.error ? (
        <Banner tone="signal" label="ERROR" body={state.error} />
      ) : null}

      {state.phase === 'interrupted' && state.interrupt ? (
        <ApprovalCard interrupt={state.interrupt} busy={busy} onResume={resume} />
      ) : null}

      <main className="mt-6 flex flex-col gap-6">
        <Orchestration state={state} />
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <ToolFeed state={state} />
          <MemoPanel state={state} />
        </div>
      </main>

      <Footer traceUrl={state.traceUrl} />
    </div>
  )
}

function Header({ threadId, phase }: { threadId?: string; phase: RunPhase }) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-4 border-b border-line pb-5">
      <div>
        <h1 className="font-mono text-lg font-semibold tracking-[0.18em] text-silver-bright">
          MARKET<span className="text-purple">PULSE</span>
        </h1>
        <p className="mt-1 font-mono text-[11px] uppercase tracking-wider text-silver-dim">
          streaming multi-agent equity research
        </p>
      </div>
      <div className="flex items-center gap-3">
        {threadId ? (
          <span className="font-mono text-[11px] tracking-wider text-silver-dim">
            RUN.{threadId.slice(0, 8)}
          </span>
        ) : null}
        <StatusPill phase={phase} />
      </div>
    </header>
  )
}

function Banner({ tone, label, body }: { tone: 'signal' | 'hiviz'; label: string; body: string }) {
  const cls =
    tone === 'signal'
      ? 'border-signal/40 bg-signal/5 text-signal'
      : 'border-hiviz/40 bg-hiviz/5 text-hiviz'
  return (
    <div className={`mt-4 rounded-md border px-4 py-3 ${cls}`}>
      <span className="font-mono text-[11px] font-medium uppercase tracking-wider">{label}</span>
      <p className="mt-1 text-xs leading-relaxed text-silver">{body}</p>
    </div>
  )
}

function Footer({ traceUrl }: { traceUrl?: string | null }) {
  return (
    <footer className="mt-8 flex items-center justify-between border-t border-line pt-4">
      <span className="font-mono text-[10px] uppercase tracking-wider text-silver-dim">
        SSE · LangGraph · confidence-gated HITL
      </span>
      {traceUrl ? (
        <a
          href={traceUrl}
          target="_blank"
          rel="noreferrer"
          className="font-mono text-[11px] tracking-wider text-cyan hover:underline"
        >
          View trace →
        </a>
      ) : (
        <span
          className="font-mono text-[10px] uppercase tracking-wider text-silver-dim"
          title="Set LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY to enable Langfuse traces"
        >
          trace · off
        </span>
      )}
    </footer>
  )
}

export default App
