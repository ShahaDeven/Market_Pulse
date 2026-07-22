import { useState } from 'react'

import type { HitlInterrupt, ResumeRequest } from '../types/events'

/** Interactive HITL approval. Appears when a run parks on `hitl.interrupt`;
 *  Approve / Reject / Edit resume the checkpointed graph and the console keeps
 *  streaming the continuation. This is the deliberate human-in-the-loop step. */
function outputText(o?: Record<string, unknown> | null): string {
  if (!o) return ''
  // No-tool path (e.g. a vague query): the sub-agent's own message.
  if (typeof o.llm_text === 'string' && o.llm_text.trim()) return o.llm_text.trim()
  // Tool path: show the actual gathered results, not the confidence reason
  // (which is already shown as "Why:" above).
  const results = o.results
  if (Array.isArray(results) && results.length > 0) {
    return results
      .map((r) => {
        const rec = (r ?? {}) as Record<string, unknown>
        const tool = typeof rec.tool === 'string' ? rec.tool : 'result'
        const val =
          typeof rec.result === 'string' ? rec.result : JSON.stringify(rec.result, null, 2)
        return `[${tool}]\n${val}`
      })
      .join('\n\n')
  }
  if (typeof o.note === 'string' && o.note.trim()) return o.note.trim()
  return JSON.stringify(o, null, 2)
}

export function ApprovalCard({
  interrupt,
  busy,
  onResume,
}: {
  interrupt: HitlInterrupt
  busy: boolean
  onResume: (body: ResumeRequest) => void
}) {
  const [mode, setMode] = useState<'choose' | 'edit'>('choose')
  const [guidance, setGuidance] = useState('')
  const [submitting, setSubmitting] = useState<ResumeRequest['decision'] | null>(null)

  const threshold = interrupt.threshold ?? 0.7
  const agentLabel = interrupt.agentName ?? interrupt.agentId
  const disabled = busy || submitting !== null
  const output = outputText(interrupt.lowConfidenceOutput)

  const act = (body: ResumeRequest) => {
    setSubmitting(body.decision)
    onResume(body)
  }

  return (
    <section className="mt-4 overflow-hidden rounded-lg border border-hiviz/50 bg-hiviz/[0.04]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hiviz/20 px-5 py-3">
        <div className="flex items-center gap-2.5">
          <span className="h-1.5 w-1.5 rounded-full bg-hiviz mp-breathe" />
          <span className="font-mono text-xs font-semibold tracking-wider text-hiviz">
            HUMAN REVIEW REQUIRED
          </span>
        </div>
        <span className="inline-flex items-center rounded border border-signal/40 bg-signal/5 px-2 py-0.5 font-mono text-[11px] tracking-wider text-signal">
          {agentLabel} · FAIL {interrupt.score.toFixed(2)} / {threshold.toFixed(2)}
        </span>
      </div>

      <div className="space-y-4 px-5 py-4">
        {interrupt.reason ? (
          <p className="text-sm leading-relaxed text-silver">
            <span className="text-silver-dim">Why: </span>
            {interrupt.reason}
          </p>
        ) : null}

        <div>
          <p className="mb-1.5 font-mono text-[10px] uppercase tracking-wider text-silver-dim">
            low-confidence output
          </p>
          <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded border border-line bg-panel px-3 py-2 font-mono text-xs leading-relaxed text-silver">
            {output || '(no output — the sub-agent gathered nothing)'}
          </pre>
        </div>

        {mode === 'edit' ? (
          <div>
            <p className="mb-1.5 font-mono text-[10px] uppercase tracking-wider text-purple">
              your guidance for the re-run
            </p>
            <textarea
              value={guidance}
              onChange={(e) => setGuidance(e.target.value)}
              rows={3}
              spellCheck={false}
              autoFocus
              placeholder="e.g. Top coffee shops in Philadelphia by review count"
              className="w-full resize-y rounded border border-purple/40 bg-panel-2 px-3 py-2 font-mono text-xs leading-relaxed text-silver-bright outline-none transition-colors focus:border-purple/70"
            />
          </div>
        ) : null}

        {mode === 'choose' ? (
          <div className="flex flex-wrap gap-2">
            <Action
              tone="cyan"
              label={submitting === 'approve' ? 'APPROVING…' : 'APPROVE'}
              onClick={() => act({ decision: 'approve' })}
              disabled={disabled}
            />
            <Action tone="purple" label="EDIT" onClick={() => setMode('edit')} disabled={disabled} />
            <Action
              tone="signal"
              label={submitting === 'reject' ? 'REJECTING…' : 'REJECT'}
              onClick={() => act({ decision: 'reject' })}
              disabled={disabled}
            />
          </div>
        ) : (
          <div className="flex flex-wrap gap-2">
            <Action
              tone="purple"
              label={submitting === 'retry' ? 'RE-RUNNING…' : 'SUBMIT & RE-RUN'}
              onClick={() => act({ decision: 'retry', editedContent: guidance.trim() })}
              disabled={disabled || guidance.trim() === ''}
            />
            <Action tone="neutral" label="CANCEL" onClick={() => setMode('choose')} disabled={disabled} />
          </div>
        )}

        <p className="font-mono text-[10px] leading-relaxed text-silver-dim">
          Approve → synthesize with a low-confidence caveat · Reject → end without a memo · Edit →
          re-run the step with your guidance
        </p>
      </div>
    </section>
  )
}

const TONES: Record<'cyan' | 'purple' | 'signal' | 'neutral', string> = {
  cyan: 'border-cyan/50 bg-cyan/10 text-cyan hover:bg-cyan/20',
  purple: 'border-purple/50 bg-purple/10 text-purple hover:bg-purple/20',
  signal: 'border-signal/50 bg-signal/10 text-signal hover:bg-signal/20',
  neutral: 'border-line bg-panel text-silver hover:border-line-bright',
}

function Action({
  tone,
  label,
  onClick,
  disabled,
}: {
  tone: keyof typeof TONES
  label: string
  onClick: () => void
  disabled: boolean
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={`rounded-md border px-4 py-2 font-mono text-xs tracking-wide transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${TONES[tone]}`}
    >
      {label}
    </button>
  )
}
