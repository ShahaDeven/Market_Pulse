import { useState } from 'react'

const EXAMPLES: { label: string; query: string; note: string }[] = [
  {
    label: 'Philadelphia coffee shop',
    query: "What's the most-reviewed coffee shop in Philadelphia?",
    note: 'yelp · 1 agent',
  },
  {
    label: 'Coffee + US unemployment',
    query: "What's the most-reviewed coffee shop in Philadelphia, and what's the current US unemployment rate?",
    note: 'yelp + fred · 2 agents',
  },
  {
    label: 'Vague query',
    query: 'Tell me about coffee shops',
    note: 'always triggers HITL',
  },
]

export function QueryBar({
  onRun,
  busy,
}: {
  onRun: (query: string) => void
  busy: boolean
}) {
  const [value, setValue] = useState('')

  const submit = () => {
    const q = value.trim()
    if (q && !busy) onRun(q)
  }

  return (
    <div className="space-y-3">
      <div className="flex items-stretch gap-2">
        <div className="relative flex-1">
          <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 font-mono text-sm text-purple">
            &gt;
          </span>
          <input
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') submit()
            }}
            placeholder="Ask an equity-research question…"
            spellCheck={false}
            className="w-full rounded-md border border-line bg-panel-2 py-2.5 pl-8 pr-3 font-mono text-sm text-silver-bright placeholder:text-silver-dim outline-none transition-colors focus:border-purple/60"
          />
        </div>
        <button
          type="button"
          onClick={submit}
          disabled={busy || value.trim() === ''}
          className="rounded-md border border-purple/50 bg-purple/10 px-5 font-mono text-sm tracking-wide text-purple transition-colors hover:bg-purple/20 disabled:cursor-not-allowed disabled:border-line disabled:bg-panel disabled:text-silver-dim"
        >
          {busy ? 'RUNNING…' : 'RUN'}
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[11px] uppercase tracking-wider text-silver-dim">try</span>
        {EXAMPLES.map((ex) => (
          <button
            key={ex.label}
            type="button"
            disabled={busy}
            onClick={() => setValue(ex.query)}
            className="group inline-flex items-center gap-2 rounded-full border border-line bg-panel px-3 py-1 text-xs text-silver transition-colors hover:border-line-bright disabled:opacity-50"
            title={ex.query}
          >
            {ex.label}
            <span className="font-mono text-[10px] text-silver-dim group-hover:text-cyan">{ex.note}</span>
          </button>
        ))}
      </div>
    </div>
  )
}
