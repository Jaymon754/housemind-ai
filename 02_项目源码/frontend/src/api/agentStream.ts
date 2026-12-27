import type { Citation, ClaimAudit, Composition, EvidenceLedger, ProviderCall } from '@/types'
import type { BeijingInputs } from './beijing'

export interface AgentStreamHandlers {
  onMeta?: (data: {
    conversation_id: string
    mode: string
    beijing?: BeijingInputs | null
    guard: { severity: string; reasons: string[]; redactions?: number }
  }) => void
  onStatus?: (data: { stage: string; label: string; mode?: string }) => void
  onToolCall?: (data: { name: string; label: string; arguments: Record<string, unknown>; reason: string }) => void
  onToolResult?: (data: { name: string; label: string; summary: string; latency_ms: number; data: Record<string, unknown> }) => void
  onToolError?: (data: { name: string; message: string }) => void
  onToken?: (text: string) => void
  onCitations?: (citations: Citation[]) => void
  onDone?: (data: { message_id: string; conversation_id: string; mode: string; suggestions: string[]; composition?: Composition | null; provider_calls?: ProviderCall[]; ledger?: EvidenceLedger | null; audit?: ClaimAudit | null }) => void
}

type HandlerPayload<K extends keyof AgentStreamHandlers> = Parameters<NonNullable<AgentStreamHandlers[K]>>[0]

export class AgentStreamInterruptedError extends Error {
  constructor() {
    super('连接在收到完成确认前中断。已取得的证据仍可查看。')
    this.name = 'AgentStreamInterruptedError'
  }
}

function parseEvent(block: string): { event: string; data: unknown } | null {
  let event = 'message'
  const lines: string[] = []
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) lines.push(line.slice(5).replace(/^ /, ''))
  }
  if (!lines.length) return null
  try {
    return { event, data: JSON.parse(lines.join('\n')) }
  } catch {
    return null
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function nonNegative(n: unknown): n is number {
  return typeof n === 'number' && Number.isFinite(n) && n >= 0
}

function isCitation(item: unknown): item is Citation {
  return isRecord(item) && nonNegative(item.index) && item.index > 0 && Number.isInteger(item.index)
    && typeof item.source_url === 'string' && /^https?:\/\//i.test(item.source_url)
    && ['title', 'section', 'source_name', 'category'].every(key => typeof item[key] === 'string')
    && (item.score === undefined || (typeof item.score === 'number' && Number.isFinite(item.score)))
}

function isComposition(data: unknown): data is Composition {
  return isRecord(data) && (data.path === 'deepseek' || data.path === 'local' || data.path === 'local-fallback')
    && (data.elapsed_ms === undefined || nonNegative(data.elapsed_ms))
    && (data.tokens == null || nonNegative(data.tokens))
}

function isProviderCall(item: unknown): item is ProviderCall {
  if (!isRecord(item) || typeof item.model !== 'string' || typeof item.result !== 'string'
    || typeof item.stage !== 'string' || !['planning', 'review', 'audit', 'composition', 'vision', 'rag'].includes(item.stage)
    || !nonNegative(item.elapsed_ms)) return false
  const price = item.tariff_cny
  if (price != null && !(Array.isArray(price) && price.length === 2 && price.every(nonNegative) && price[1] >= price[0])) return false
  return ['input_tokens', 'output_tokens', 'total_tokens'].every(k => item[k] == null || (nonNegative(item[k]) && Number.isSafeInteger(item[k])))
}

function isLedger(value: unknown): value is EvidenceLedger {
  if (!isRecord(value) || !Array.isArray(value.items) || !nonNegative(value.covered)
    || !nonNegative(value.total) || value.covered > value.total
    || value.total !== value.items.length
    || !['covered', 'partial', 'blocked', 'needs_input'].includes(String(value.verdict))) return false
  return value.items.every(item => isRecord(item)
    && typeof item.id === 'string' && typeof item.label === 'string' && typeof item.detail === 'string'
    && ['covered', 'missing', 'blocked', 'needs_input'].includes(String(item.status))
    && Array.isArray(item.evidence) && item.evidence.every(text => typeof text === 'string'))
}

function isAudit(value: unknown): value is ClaimAudit {
  if (!isRecord(value) || typeof value.model !== 'string'
    || !['pass', 'flag'].includes(String(value.verdict))
    || !Array.isArray(value.findings) || value.findings.length > 5
    || (value.elapsed_ms != null && !nonNegative(value.elapsed_ms))
    || (value.verdict === 'pass' && value.findings.length > 0)
    || (value.verdict === 'flag' && value.findings.length === 0)) return false
  return value.findings.every(item => isRecord(item)
    && typeof item.span === 'string' && item.span.length >= 4 && item.span.length <= 160
    && typeof item.note === 'string' && item.note.length >= 4 && item.note.length <= 220
    && ['number', 'period', 'source', 'assumption', 'unsupported'].includes(String(item.kind)))
}

function isDone(value: unknown): value is HandlerPayload<'onDone'> {
  return isRecord(value) && typeof value.message_id === 'string' && value.message_id.length > 0
    && typeof value.conversation_id === 'string' && value.conversation_id.length > 0
    && typeof value.mode === 'string' && (value.composition == null || isComposition(value.composition))
    && (value.provider_calls === undefined || (Array.isArray(value.provider_calls) && value.provider_calls.every(isProviderCall)))
    && (value.ledger == null || isLedger(value.ledger))
    && (value.audit == null || isAudit(value.audit))
    && Array.isArray(value.suggestions) && value.suggestions.every((item) => typeof item === 'string')
}

// Only a complete, valid done event can finish a turn. EOF and transport
// failures preserve everything already emitted and let the UI offer retry.
export async function readAgentEvents(
  source: ReadableStream<Uint8Array>,
  handlers: AgentStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const reader = source.getReader()
  const decoder = new TextDecoder()
  const cancelRead = () => { void reader.cancel().catch(() => {}) }
  signal?.addEventListener('abort', cancelRead, { once: true })
  let buffer = ''
  try {
    while (true) {
      signal?.throwIfAborted()
      let next: ReadableStreamReadResult<Uint8Array>
      try {
        next = await reader.read()
      } catch (err) {
        signal?.throwIfAborted()
        if (err instanceof Error && err.name === 'AbortError') throw err
        throw new AgentStreamInterruptedError()
      }
      signal?.throwIfAborted()
      if (next.done) throw new AgentStreamInterruptedError()
      buffer += decoder.decode(next.value, { stream: true })
      const blocks = buffer.split(/\r?\n\r?\n/)
      buffer = blocks.pop() ?? ''
      for (const block of blocks) {
        const parsed = parseEvent(block)
        if (!parsed) {
          if (/^data:/m.test(block)) throw new AgentStreamInterruptedError()
          continue
        }
        const { event, data } = parsed
        if (event === 'citations') {
          if (!Array.isArray(data) || !data.every(isCitation) || new Set(data.map(c => c.index)).size !== data.length) {
            throw new AgentStreamInterruptedError()
          }
          handlers.onCitations?.(data)
          continue
        }
        if (!isRecord(data)) throw new AgentStreamInterruptedError()
        switch (event) {
          case 'meta':
            if (typeof data.conversation_id === 'string' && typeof data.mode === 'string') {
              handlers.onMeta?.(data as HandlerPayload<'onMeta'>)
            }
            break
          case 'status':
            if (typeof data.label === 'string' && typeof data.stage === 'string') {
              handlers.onStatus?.(data as HandlerPayload<'onStatus'>)
            }
            break
          case 'tool_call':
            if (typeof data.name !== 'string' || typeof data.label !== 'string' || !isRecord(data.arguments)
              || typeof data.reason !== 'string') throw new AgentStreamInterruptedError()
            handlers.onToolCall?.({ name: data.name, label: data.label, arguments: data.arguments, reason: data.reason })
            break
          case 'tool_result':
            if (typeof data.name !== 'string' || typeof data.label !== 'string' || typeof data.summary !== 'string'
              || !nonNegative(data.latency_ms) || !isRecord(data.data)) throw new AgentStreamInterruptedError()
            handlers.onToolResult?.({ name: data.name, label: data.label, summary: data.summary, latency_ms: data.latency_ms, data: data.data })
            break
          case 'tool_error':
            if (typeof data.name === 'string' && typeof data.message === 'string') {
              handlers.onToolError?.(data as HandlerPayload<'onToolError'>)
            }
            break
          case 'token':
            if (typeof data.text !== 'string') throw new AgentStreamInterruptedError()
            handlers.onToken?.(data.text)
            break
          case 'done':
            if (isDone(data)) {
              handlers.onDone?.(data)
              return
            }
            break
        }
      }
    }
  } finally {
    signal?.removeEventListener('abort', cancelRead)
    cancelRead()
    reader.releaseLock()
  }
}
