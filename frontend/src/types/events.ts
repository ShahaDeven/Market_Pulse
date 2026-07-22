/**
 * MarketPulse SSE event contract — TypeScript mirror.
 *
 * Canonical source: `backend/events.py`. Keep this file in lockstep with it.
 * Each event arrives as a *named* SSE event; `EventName` is the discriminator
 * and `EventPayloads[name]` is that event's payload shape.
 *
 * `hitl.interrupt`, `run.finished`, and `error` are TERMINAL — the client
 * closes the EventSource on receiving one (Phase 2 wires this).
 */

export type AgentId = 'yelp' | 'sec' | 'fred'

/** Supervisor routing target token. */
export type RouteTarget = AgentId | 'synthesize' | 'done'

export interface RunStarted {
  threadId: string
  query: string
}

export interface SupervisorRouting {
  decision: string
  targetAgent: string
  reasoning: string
}

export interface AgentStarted {
  agentId: string
  agentName: string
}

export interface ToolCalled {
  agentId: string
  toolName: string
  args: Record<string, unknown>
}

export interface ToolResult {
  agentId: string
  toolName: string
  summary: string
}

export interface AgentConfidence {
  agentId: string
  score: number
  threshold: number
  passed: boolean
}

export interface AgentFinished {
  agentId: string
  outputSummary: string
}

export interface HitlInterrupt {
  agentId: string
  score: number
  lowConfidenceOutput: Record<string, unknown> | null
  agentName?: string | null
  threshold?: number | null
  reason?: string | null
  lowConfidenceAgents: Array<Record<string, unknown>>
}

export interface MemoToken {
  text: string
}

export interface RunFinished {
  threadId: string
  langfuseTraceUrl: string | null
}

export interface ErrorEvent {
  message: string
}

/** Map of SSE event name -> payload type. */
export interface EventPayloads {
  'run.started': RunStarted
  'supervisor.routing': SupervisorRouting
  'agent.started': AgentStarted
  'tool.called': ToolCalled
  'tool.result': ToolResult
  'agent.confidence': AgentConfidence
  'agent.finished': AgentFinished
  'hitl.interrupt': HitlInterrupt
  'memo.token': MemoToken
  'run.finished': RunFinished
  error: ErrorEvent
}

export type EventName = keyof EventPayloads

export const EVENT_NAMES: EventName[] = [
  'run.started',
  'supervisor.routing',
  'agent.started',
  'tool.called',
  'tool.result',
  'agent.confidence',
  'agent.finished',
  'hitl.interrupt',
  'memo.token',
  'run.finished',
  'error',
]

export const TERMINAL_EVENTS: EventName[] = [
  'hitl.interrupt',
  'run.finished',
  'error',
]

/** Resume decision sent to POST /runs/{threadId}/resume. */
export type ResumeDecision = 'approve' | 'reject' | 'retry'

export interface ResumeRequest {
  decision: ResumeDecision
  editedContent?: string
}
