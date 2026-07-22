import type { RunState } from '../hooks/useRun'

export function MemoPanel({ state }: { state: RunState }) {
  const streaming = state.memoStreaming
  const hasMemo = state.memo.length > 0
  const rejected = state.phase === 'finished' && !hasMemo && state.lastDecision === 'reject'
  const status = streaming
    ? 'SYNTHESIZING'
    : state.phase === 'finished' && hasMemo
      ? 'COMPLETE'
      : rejected
        ? 'REJECTED'
        : ''
  const statusColor = streaming ? 'text-purple' : rejected ? 'text-signal' : 'text-cyan'

  return (
    <section className="flex min-h-[16rem] flex-col rounded-lg border border-line bg-panel/60 p-5">
      <div className="flex items-baseline justify-between">
        <h2 className="font-mono text-xs uppercase tracking-[0.2em] text-silver-dim">Memo</h2>
        {status ? (
          <span className={`font-mono text-[10px] uppercase tracking-wider ${statusColor}`}>{status}</span>
        ) : null}
      </div>

      <div className="mt-4 flex-1">
        {hasMemo ? (
          <p className="whitespace-pre-wrap text-sm leading-relaxed text-silver">
            {state.memo}
            {streaming ? <span className="mp-cursor ml-0.5 text-purple">▍</span> : null}
          </p>
        ) : (
          <div className="flex h-full items-center justify-center">
            <p className="font-mono text-xs text-silver-dim">
              {rejected
                ? 'Rejected at review — no memo produced.'
                : state.phase === 'interrupted'
                  ? 'Paused for human review.'
                  : state.phase === 'idle'
                    ? 'The synthesized memo will stream here.'
                    : 'Awaiting synthesis…'}
            </p>
          </div>
        )}
      </div>
    </section>
  )
}
