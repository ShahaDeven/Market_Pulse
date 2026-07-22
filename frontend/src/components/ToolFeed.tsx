import { AGENT_ORDER } from '../hooks/useRun'
import type { RunState, ToolItem } from '../hooks/useRun'

const AGENT_ACCENT: Record<string, string> = {
  yelp: 'var(--color-cyan)',
  sec: 'var(--color-purple)',
  fred: 'var(--color-hiviz)',
}

function compactArgs(args?: Record<string, unknown>): string {
  if (!args || Object.keys(args).length === 0) return '()'
  const s = JSON.stringify(args)
  return s.length > 80 ? `(${s.slice(1, 79)}…)` : `(${s.slice(1, -1)})`
}

export function ToolFeed({ state }: { state: RunState }) {
  const grouped = AGENT_ORDER.map((id) => ({
    id,
    name: state.agents[id]?.name ?? id,
    items: state.tools.filter((t) => t.agentId === id),
  })).filter((g) => g.items.length > 0)

  return (
    <section className="flex min-h-[16rem] flex-col rounded-lg border border-line bg-panel/60 p-5">
      <div className="flex items-baseline justify-between">
        <h2 className="font-mono text-xs uppercase tracking-[0.2em] text-silver-dim">Tool feed</h2>
        <span className="font-mono text-[10px] uppercase tracking-wider text-silver-dim">
          {state.tools.length} call{state.tools.length === 1 ? '' : 's'}
        </span>
      </div>

      {grouped.length === 0 ? (
        <div className="flex flex-1 items-center justify-center">
          <p className="font-mono text-xs text-silver-dim">
            {state.phase === 'idle'
              ? 'Awaiting a run.'
              : state.phase === 'creating' || state.phase === 'streaming'
                ? 'No tool activity yet…'
                : 'No tools were called.'}
          </p>
        </div>
      ) : (
        <div className="mt-4 space-y-5">
          {grouped.map((g) => (
            <div key={g.id}>
              <div className="mb-2 flex items-center gap-2">
                <span className="h-2 w-2 rounded-sm" style={{ background: AGENT_ACCENT[g.id] }} />
                <span className="font-mono text-[11px] uppercase tracking-wider text-silver">{g.name}</span>
              </div>
              <ul className="space-y-2 border-l border-line pl-3">
                {g.items.map((t) => (
                  <ToolLine key={t.key} item={t} accent={AGENT_ACCENT[g.id]} />
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}

function ToolLine({ item, accent }: { item: ToolItem; accent: string }) {
  return (
    <li className="font-mono text-xs leading-relaxed">
      <div className="text-silver-bright">
        <span style={{ color: accent }}>→</span> {item.toolName}
        <span className="text-silver-dim">{compactArgs(item.args)}</span>
      </div>
      {item.summary !== undefined ? (
        <div className="mt-0.5 truncate text-silver-dim" title={item.summary}>
          <span className="text-cyan">←</span> {item.summary || '(empty)'}
        </div>
      ) : (
        <div className="mt-0.5 text-silver-dim">
          <span className="mp-breathe">← …</span>
        </div>
      )}
    </li>
  )
}
