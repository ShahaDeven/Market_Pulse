import type { RunPhase } from '../hooks/useRun'

const META: Record<RunPhase, { label: string; dot: string; text: string; live?: boolean }> = {
  idle: { label: 'IDLE', dot: 'bg-silver-dim', text: 'text-silver-dim' },
  creating: { label: 'CONNECTING', dot: 'bg-hiviz', text: 'text-hiviz', live: true },
  streaming: { label: 'STREAMING', dot: 'bg-hiviz', text: 'text-hiviz', live: true },
  interrupted: { label: 'AWAITING REVIEW', dot: 'bg-hiviz', text: 'text-hiviz' },
  finished: { label: 'COMPLETE', dot: 'bg-cyan', text: 'text-cyan' },
  error: { label: 'ERROR', dot: 'bg-signal', text: 'text-signal' },
}

export function StatusPill({ phase }: { phase: RunPhase }) {
  const m = META[phase]
  return (
    <span
      className={`inline-flex items-center gap-2 rounded-full border border-line bg-panel px-3 py-1 font-mono text-xs tracking-wider ${m.text}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${m.dot} ${m.live ? 'mp-breathe' : ''}`} />
      {m.label}
    </span>
  )
}
