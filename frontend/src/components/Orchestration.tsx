import { AGENT_ORDER } from '../hooks/useRun'
import type { AgentUI, RunState } from '../hooks/useRun'

/** The orchestration view — the "money shot". Supervisor routes; three
 *  sub-agent nodes light up as they run and land a PASS/FAIL confidence verdict.
 *  Laid out as a telemetry bus so connectivity + the live path read at a glance. */
export function Orchestration({ state }: { state: RunState }) {
  const lastRouting = state.routingLog[state.routingLog.length - 1]
  const synthActive = state.activeTarget === 'synthesize' || state.memoStreaming

  return (
    <section className="rounded-lg border border-line bg-panel/60 p-5">
      <Header />

      {/* Supervisor */}
      <div className="mt-4 flex justify-center">
        <SupervisorNode
          reasoning={lastRouting?.reasoning}
          target={state.activeTarget}
          decisions={state.routingLog.length}
        />
      </div>

      {/* Fan-out connectors (supervisor → sub-agents). Hidden on the mobile
          stack, where the vertical order already reads as the flow. */}
      <div className="relative hidden h-10 sm:block" aria-hidden="true">
        <svg className="absolute inset-0 h-full w-full" viewBox="0 0 100 100" preserveAspectRatio="none">
          {AGENT_ORDER.map((id, i) => {
            const x = [16.67, 50, 83.33][i]
            const hot = state.agents[id]?.status === 'running' || state.activeTarget === id
            return (
              <line
                key={id}
                x1="50"
                y1="0"
                x2={x}
                y2="100"
                stroke={hot ? 'var(--color-cyan)' : 'var(--color-line-bright)'}
                strokeWidth={1}
                vectorEffect="non-scaling-stroke"
                className={hot ? 'mp-flow' : ''}
              />
            )
          })}
        </svg>
      </div>

      {/* Sub-agents */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        {AGENT_ORDER.map((id) => (
          <AgentNode key={id} agent={state.agents[id]} active={state.activeTarget === id} />
        ))}
      </div>

      {/* Synthesis terminal */}
      <div className="mt-4 flex items-center justify-center gap-2 font-mono text-[11px] tracking-wider">
        <span
          className={`h-1.5 w-1.5 rounded-full ${synthActive ? 'bg-purple mp-breathe' : state.phase === 'finished' ? 'bg-cyan' : 'bg-line-bright'}`}
        />
        <span className={synthActive ? 'text-purple' : state.phase === 'finished' ? 'text-cyan' : 'text-silver-dim'}>
          {synthActive ? 'SYNTHESIZING' : state.phase === 'finished' ? 'MEMO SYNTHESIZED' : 'SYNTHESIZE'}
        </span>
      </div>
    </section>
  )
}

function Header() {
  return (
    <div className="flex items-baseline justify-between">
      <h2 className="font-mono text-xs uppercase tracking-[0.2em] text-silver-dim">Orchestration</h2>
      <span className="font-mono text-[10px] uppercase tracking-wider text-silver-dim">
        supervisor · 3 sub-agents
      </span>
    </div>
  )
}

function SupervisorNode({
  reasoning,
  target,
  decisions,
}: {
  reasoning?: string
  target?: string
  decisions: number
}) {
  return (
    <div className="w-full max-w-md rounded-md border border-purple/40 bg-purple/5 px-4 py-3">
      <div className="flex items-center justify-between">
        <span className="font-mono text-xs font-medium tracking-wider text-purple">SUPERVISOR</span>
        <span className="font-mono text-[10px] tracking-wider text-silver-dim">
          {decisions > 0 ? `route #${decisions}` : 'idle'}
          {target ? ` → ${target}` : ''}
        </span>
      </div>
      <p className="mt-1.5 line-clamp-2 text-xs leading-relaxed text-silver">
        {reasoning ?? 'Awaiting a query to route.'}
      </p>
    </div>
  )
}

function AgentNode({ agent, active }: { agent?: AgentUI; active: boolean }) {
  if (!agent) return null
  const running = agent.status === 'running'
  const finished = agent.status === 'finished'

  const borderColor = running
    ? 'border-cyan/50'
    : active
      ? 'border-cyan/30'
      : finished
        ? 'border-line-bright'
        : 'border-line'

  return (
    <div
      className={`w-full rounded-md border bg-panel px-3.5 py-3 transition-colors ${borderColor}`}
      style={running ? { boxShadow: '0 0 0 1px color-mix(in srgb, var(--color-cyan) 30%, transparent)' } : undefined}
    >
      <div className="flex items-center justify-between">
        <span className={`font-mono text-xs tracking-wide ${finished || running ? 'text-silver-bright' : 'text-silver-dim'}`}>
          {agent.name}
        </span>
        <StatusTag status={agent.status} active={active} />
      </div>

      <div className="mt-2 flex items-center justify-between">
        <span className="font-mono text-[10px] uppercase tracking-wider text-silver-dim">
          {agent.toolCount} tool{agent.toolCount === 1 ? '' : 's'}
        </span>
        {agent.confidence ? <ConfidenceBadge c={agent.confidence} /> : <span className="font-mono text-[10px] text-silver-dim">—</span>}
      </div>
    </div>
  )
}

function StatusTag({ status, active }: { status: AgentUI['status']; active: boolean }) {
  if (status === 'running') {
    return (
      <span className="inline-flex items-center gap-1.5 font-mono text-[10px] tracking-wider text-cyan">
        <span className="h-1 w-1 rounded-full bg-cyan mp-breathe" />
        RUNNING
      </span>
    )
  }
  if (status === 'finished') {
    return <span className="font-mono text-[10px] tracking-wider text-silver-dim">DONE</span>
  }
  return (
    <span className={`font-mono text-[10px] tracking-wider ${active ? 'text-cyan' : 'text-silver-dim'}`}>
      {active ? 'QUEUED' : 'IDLE'}
    </span>
  )
}

function ConfidenceBadge({ c }: { c: NonNullable<AgentUI['confidence']> }) {
  const cls = c.passed
    ? 'border-cyan/40 bg-cyan/5 text-cyan'
    : 'border-signal/40 bg-signal/5 text-signal'
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-1.5 py-0.5 font-mono text-[10px] tracking-wider ${cls}`}
      title={`confidence ${c.score.toFixed(2)} vs threshold ${c.threshold.toFixed(2)}`}
    >
      {c.passed ? 'PASS' : 'FAIL'} · {c.score.toFixed(2)}
    </span>
  )
}
