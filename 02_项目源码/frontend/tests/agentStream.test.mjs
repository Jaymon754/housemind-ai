import assert from 'node:assert/strict'
import { test } from 'node:test'
import { AgentStreamInterruptedError, readAgentEvents } from '../src/api/agentStream.ts'

const finish = { message_id: 'answer', conversation_id: 'case', mode: 'beijing-local', suggestions: [] }

function frame(event, data, newline = '\n') {
  return `event: ${event}${newline}data: ${JSON.stringify(data)}${newline}${newline}`
}

function bytesByChunk(value, chunkSize = 7) {
  const bytes = new TextEncoder().encode(value)
  return new ReadableStream({
    start(controller) {
      for (let start = 0; start < bytes.length; start += chunkSize) {
        controller.enqueue(bytes.slice(start, start + chunkSize))
      }
      controller.close()
    },
  })
}

test('CRLF and split UTF-8 preserve content and stop after the first valid done', async () => {
  const stream = bytesByChunk(
    frame('token', { text: '北京已返回估值' }, '\r\n')
    + frame('done', finish, '\r\n')
    + frame('token', { text: 'ignored' }),
    1,
  )
  const events = []
  await readAgentEvents(stream, { onToken: (token) => events.push(token), onDone: (data) => events.push(data) })
  assert.deepEqual(events, ['北京已返回估值', finish])
})

test('EOF reports interruption and preserves already received evidence', async () => {
  const tools = []
  const content = []
  const stream = bytesByChunk(frame('tool_result', { name: 'estimate', summary: '历史估价', label: '估值', latency_ms: 2, data: {} }) + frame('token', { text: '已查到' }))
  await assert.rejects(readAgentEvents(stream, {
    onToolResult: (data) => tools.push(data.name),
    onToken: (text) => content.push(text),
    onDone: () => assert.fail('EOF must not complete a turn'),
  }), AgentStreamInterruptedError)
  assert.deepEqual(tools, ['estimate'])
  assert.deepEqual(content, ['已查到'])
})

test('incomplete or invalid done events never mark a turn as successful', async () => {
  for (const message of [frame('done', finish).trimEnd(), frame('done', { message_id: 'answer' })]) {
    await assert.rejects(readAgentEvents(bytesByChunk(message), {
      onDone: () => assert.fail('invalid done must not complete a turn'),
    }), AgentStreamInterruptedError)
  }
})

test('an explicit cancel unblocks a pending read and remains an AbortError', async () => {
  const controller = new AbortController()
  const read = readAgentEvents(new ReadableStream({}), {}, controller.signal)
  controller.abort()
  await assert.rejects(read, { name: 'AbortError' })
})


test('malformed evidence or an unsafe link invalidates even a completed stream', async () => {
  const source = { index: 1, title: '证据', source_name: '来源', section: '节', category: '北京', source_url: 'https://example.com' }
  for (const invalid of [
    frame('tool_result', { name: 'test', label: 'test', summary: 'test', data: {}, latency_ms: -2 }),
    frame('tool_call', { name: 'test', label: 'test', arguments: [] }),
    frame('citations', [{ ...source, source_url: 'javascript:void(0)' }]),
    frame('citations', [source, source]),
    'event: token\ndata: {broken}\n\n',
  ]) {
    await assert.rejects(readAgentEvents(bytesByChunk(invalid + frame('done', finish)), {}), AgentStreamInterruptedError)
  }
  let actual
  await readAgentEvents(bytesByChunk(frame('citations', [source]) + frame('done', finish)), { onCitations: v => { actual = v } })
  assert.deepEqual(actual, [source])
})


test('usage counters survive done and impossible billing ranges invalidate it', async () => {
  const call = { stage: 'planning', result: 'received', elapsed_ms: 8, model: 'deepseek-flash', total_tokens: 88 }
  let actual
  await readAgentEvents(bytesByChunk(frame('done', { ...finish, provider_calls: [call] })), {
    onDone: data => { actual = data.provider_calls },
  })
  assert.deepEqual(actual, [call])
  for (const bad of [{ total_tokens: -1 }, { stage: 'unknown' }, { tariff_cny: [2, 1] }]) {
    const payload = { ...finish, provider_calls: [{ ...call, ...bad }] }
    await assert.rejects(readAgentEvents(bytesByChunk(frame('done', payload)), {}), AgentStreamInterruptedError)
  }
})

test('evidence ledger survives done and inconsistent counts are rejected', async () => {
  const ledger = {
    items: [{ id: 'valuation', label: '历史估值、区间与可比样本', status: 'covered', detail: '成交工具返回完整结果。', evidence: ['成交估值'] }],
    covered: 1, total: 1, verdict: 'covered',
  }
  let actual
  await readAgentEvents(bytesByChunk(frame('done', { ...finish, ledger })), {
    onDone: data => { actual = data.ledger },
  })
  assert.deepEqual(actual, ledger)
  for (const bad of [{ ...ledger, covered: 2 }, { ...ledger, total: 2 }, { ...ledger, items: [{ ...ledger.items[0], status: 'done' }] }]) {
    await assert.rejects(readAgentEvents(bytesByChunk(frame('done', { ...finish, ledger: bad })), {}), AgentStreamInterruptedError)
  }
})

test('cross-model audit survives done and inconsistent verdicts are rejected', async () => {
  const finding = { span: '全市挂牌均值折算月租 7,632.90 元', kind: 'assumption', note: '未标明这是城市挂牌样本假设。' }
  const audit = { model: 'deepseek-v4-pro', verdict: 'flag', findings: [finding], elapsed_ms: 22 }
  const calls = [
    { stage: 'review', model: 'deepseek-flash', result: 'received', elapsed_ms: 16 },
    { stage: 'audit', model: audit.model, result: 'received', elapsed_ms: 22 },
  ]
  let actual
  await readAgentEvents(bytesByChunk(frame('done', { ...finish, audit, provider_calls: calls })), {
    onDone: data => { actual = data },
  })
  assert.deepEqual(actual.audit, audit)
  assert.deepEqual(actual.provider_calls, calls)
  for (const bad of [
    { ...audit, verdict: 'pass' },
    { ...audit, findings: [] },
    { ...audit, findings: [{ ...finding, kind: 'style' }] },
    { ...audit, elapsed_ms: -1 },
  ]) {
    await assert.rejects(readAgentEvents(bytesByChunk(frame('done', { ...finish, audit: bad })), {}), AgentStreamInterruptedError)
  }
})
