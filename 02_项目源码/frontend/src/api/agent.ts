import { BASE } from './client'
import { readAgentEvents, type AgentStreamHandlers } from './agentStream'
import type { BeijingInputs } from './beijing'

export interface AgentStreamPayload {
  message: string
  conversation_id?: string | null
  image_id?: string | null
  beijing?: BeijingInputs | null
  market?: 'beijing'
}

export async function streamAgent(
  payload: AgentStreamPayload,
  handlers: AgentStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${BASE}/api/agent/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: BASE ? 'include' : 'same-origin',
    body: JSON.stringify(payload),
    signal,
  })
  if (!response.ok) {
    let detail = `Agent 请求失败（${response.status}）`
    try {
      const data = await response.json()
      if (typeof data.detail === 'string') detail = data.detail
    } catch {
      /* noop */
    }
    throw new Error(detail)
  }
  if (!response.body) throw new Error('浏览器不支持流式响应')
  if (!response.headers.get('content-type')?.includes('text/event-stream')) throw new Error('分析服务返回了无效的流式响应')
  await readAgentEvents(response.body, handlers, signal)
}
