/**
 * useRun — owns one run's lifecycle: POST /runs, open the SSE stream, and fold
 * the typed event contract into render-ready state via a reducer (so the
 * EventSource callbacks never touch stale state).
 *
 * Terminal handling: `hitl.interrupt` / `run.finished` / a server `error` event
 * end the stream; we close the EventSource so it does not auto-reconnect. The
 * SSE `error` event and the native connection-error event share the name
 * "error", so we disambiguate by whether the event carries string `.data`.
 */

import { useCallback, useReducer, useRef } from 'react'

import { createRun, resumeRun, streamUrl } from '../lib/api'
import type { EventName, EventPayloads, ResumeDecision, ResumeRequest } from '../types/events'
import { EVENT_NAMES } from '../types/events'

export type RunPhase = 'idle' | 'creating' | 'streaming' | 'interrupted' | 'finished' | 'error'
export type AgentStatus = 'idle' | 'running' | 'finished'

export interface AgentUI {
  id: string
  name: string
  status: AgentStatus
  confidence?: { score: number; threshold: number; passed: boolean }
  outputSummary?: string
  toolCount: number
}

export interface ToolItem {
  key: string
  agentId: string
  toolName: string
  args?: Record<string, unknown>
  summary?: string
}

export interface RunState {
  phase: RunPhase
  threadId?: string
  query?: string
  activeTarget?: string
  routingLog: { targetAgent: string; reasoning: string }[]
  agents: Record<string, AgentUI>
  tools: ToolItem[]
  memo: string
  memoStreaming: boolean
  interrupt?: EventPayloads['hitl.interrupt']
  lastDecision?: ResumeDecision
  traceUrl?: string | null
  error?: string
}

export const AGENT_ORDER = ['yelp', 'sec', 'fred'] as const
const AGENT_NAMES: Record<string, string> = {
  yelp: 'Yelp Sentiment',
  sec: 'SEC EDGAR',
  fred: 'FRED Macro',
}

function freshAgents(): Record<string, AgentUI> {
  const out: Record<string, AgentUI> = {}
  for (const id of AGENT_ORDER) {
    out[id] = { id, name: AGENT_NAMES[id], status: 'idle', toolCount: 0 }
  }
  return out
}

const INITIAL: RunState = {
  phase: 'idle',
  routingLog: [],
  agents: freshAgents(),
  tools: [],
  memo: '',
  memoStreaming: false,
}

type Action =
  | { t: 'reset'; query: string }
  | { t: 'created'; threadId: string }
  | { t: 'phase'; phase: RunPhase; error?: string }
  | { t: 'resuming'; decision: ResumeDecision }
  | { t: 'sse'; name: EventName; data: unknown }

function updateAgent(state: RunState, id: string, fn: (a: AgentUI) => AgentUI): RunState {
  const current = state.agents[id]
  if (!current) return state
  return { ...state, agents: { ...state.agents, [id]: fn(current) } }
}

function lastIndex<T>(arr: T[], pred: (t: T) => boolean): number {
  for (let i = arr.length - 1; i >= 0; i--) {
    if (pred(arr[i])) return i
  }
  return -1
}

function applyEvent(state: RunState, name: EventName, raw: unknown): RunState {
  switch (name) {
    case 'run.started': {
      const d = raw as EventPayloads['run.started']
      return { ...state, phase: 'streaming', threadId: d.threadId, query: d.query }
    }
    case 'supervisor.routing': {
      const d = raw as EventPayloads['supervisor.routing']
      return {
        ...state,
        activeTarget: d.targetAgent,
        routingLog: [...state.routingLog, { targetAgent: d.targetAgent, reasoning: d.reasoning }],
      }
    }
    case 'agent.started': {
      const d = raw as EventPayloads['agent.started']
      // Clear any prior verdict so a re-run (Edit → retry) doesn't show a stale
      // FAIL badge while it re-gathers.
      return updateAgent(state, d.agentId, (a) => ({ ...a, status: 'running', confidence: undefined }))
    }
    case 'tool.called': {
      const d = raw as EventPayloads['tool.called']
      const key = `${d.agentId}:${d.toolName}:${state.tools.length}`
      const withTool = {
        ...state,
        tools: [...state.tools, { key, agentId: d.agentId, toolName: d.toolName, args: d.args }],
      }
      return updateAgent(withTool, d.agentId, (a) => ({ ...a, toolCount: a.toolCount + 1 }))
    }
    case 'tool.result': {
      const d = raw as EventPayloads['tool.result']
      const idx = lastIndex(
        state.tools,
        (t) => t.agentId === d.agentId && t.toolName === d.toolName && t.summary === undefined,
      )
      if (idx === -1) return state
      const tools = state.tools.slice()
      tools[idx] = { ...tools[idx], summary: d.summary }
      return { ...state, tools }
    }
    case 'agent.confidence': {
      const d = raw as EventPayloads['agent.confidence']
      return updateAgent(state, d.agentId, (a) => ({
        ...a,
        confidence: { score: d.score, threshold: d.threshold, passed: d.passed },
      }))
    }
    case 'agent.finished': {
      const d = raw as EventPayloads['agent.finished']
      return updateAgent(state, d.agentId, (a) => ({
        ...a,
        status: 'finished',
        outputSummary: d.outputSummary,
      }))
    }
    case 'hitl.interrupt': {
      const d = raw as EventPayloads['hitl.interrupt']
      return { ...state, phase: 'interrupted', interrupt: d, activeTarget: undefined }
    }
    case 'memo.token': {
      const d = raw as EventPayloads['memo.token']
      return { ...state, memo: state.memo + d.text, memoStreaming: true, activeTarget: 'synthesize' }
    }
    case 'run.finished': {
      const d = raw as EventPayloads['run.finished']
      return {
        ...state,
        phase: 'finished',
        memoStreaming: false,
        traceUrl: d.langfuseTraceUrl,
        activeTarget: undefined,
      }
    }
    case 'error': {
      const d = raw as EventPayloads['error']
      return { ...state, phase: 'error', error: d.message, memoStreaming: false }
    }
    default:
      return state
  }
}

function reducer(state: RunState, action: Action): RunState {
  switch (action.t) {
    case 'reset':
      return { ...INITIAL, agents: freshAgents(), tools: [], phase: 'creating', query: action.query }
    case 'created':
      return { ...state, threadId: action.threadId }
    case 'phase':
      return { ...state, phase: action.phase, error: action.error ?? state.error }
    case 'resuming':
      // Continue the same run: drop the parked interrupt and go back to
      // streaming, but keep the accumulated agents/tools/memo/routing.
      return { ...state, phase: 'streaming', interrupt: undefined, memoStreaming: false, lastDecision: action.decision }
    case 'sse':
      return applyEvent(state, action.name, action.data)
    default:
      return state
  }
}

export function useRun() {
  const [state, dispatch] = useReducer(reducer, INITIAL)
  const esRef = useRef<EventSource | null>(null)
  const terminalRef = useRef(false)

  const closeStream = useCallback(() => {
    esRef.current?.close()
    esRef.current = null
  }, [])

  const openStream = useCallback(
    (threadId: string) => {
      closeStream()
      terminalRef.current = false
      const es = new EventSource(streamUrl(threadId))
      esRef.current = es

      for (const name of EVENT_NAMES) {
        if (name === 'error') continue // handled below (collides with native error)
        es.addEventListener(name, (ev) => {
          let data: unknown = {}
          try {
            data = JSON.parse((ev as MessageEvent).data)
          } catch {
            /* keep {} */
          }
          dispatch({ t: 'sse', name, data })
          if (name === 'hitl.interrupt' || name === 'run.finished') {
            terminalRef.current = true
            closeStream()
          }
        })
      }

      es.addEventListener('error', (ev) => {
        const me = ev as MessageEvent
        if (typeof me.data === 'string') {
          // Server-sent `event: error`.
          let data: unknown = {}
          try {
            data = JSON.parse(me.data)
          } catch {
            /* keep {} */
          }
          dispatch({ t: 'sse', name: 'error', data })
          terminalRef.current = true
          closeStream()
        } else if (!terminalRef.current) {
          // Native connection drop before any terminal event.
          closeStream()
          dispatch({ t: 'phase', phase: 'error', error: 'stream connection lost' })
        }
      })
    },
    [closeStream],
  )

  const start = useCallback(
    async (query: string) => {
      closeStream()
      dispatch({ t: 'reset', query })
      try {
        const { threadId } = await createRun(query)
        dispatch({ t: 'created', threadId })
        openStream(threadId)
      } catch (e) {
        dispatch({ t: 'phase', phase: 'error', error: e instanceof Error ? e.message : String(e) })
      }
    },
    [closeStream, openStream],
  )

  // Resume a parked (HITL) run: POST the decision, then re-open the stream and
  // keep rendering the continuation.
  const resume = useCallback(
    async (body: ResumeRequest) => {
      const threadId = state.threadId
      if (!threadId) return
      try {
        await resumeRun(threadId, body)
        dispatch({ t: 'resuming', decision: body.decision })
        openStream(threadId)
      } catch (e) {
        dispatch({ t: 'phase', phase: 'error', error: e instanceof Error ? e.message : String(e) })
      }
    },
    [state.threadId, openStream],
  )

  return { state, start, resume }
}
