<script setup lang="ts">
import { computed, markRaw, nextTick, onBeforeUnmount, onMounted, ref, watch, type Component } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import {
  ArrowUp,
  BookOpen,
  Bot,
  Building2,
  Calculator,
  ChevronRight,
  History,
  ImagePlus,
  MapPin,
  MessageSquarePlus,
  ScanEye,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Wrench,
  X,
} from 'lucide-vue-next'
import { api } from '@/api'
import { streamAgent, type AgentStreamPayload } from '@/api/agent'
import { AgentStreamInterruptedError } from '@/api/agentStream'
import { apiAssetUrl } from '@/api/client'
import type { BeijingInputs } from '@/api/beijing'
import type { AgentConversation, AgentToolCall, ChatMessage, Citation, Meta } from '@/types'
import { useAppStore } from '@/stores/app'
import { useAnalysisStore } from '@/stores/analysis'
import { useToastStore } from '@/stores/toast'
import { dateCN, timeCN } from '@/lib/format'
import PageHeader from '@/components/PageHeader.vue'
import AgentEvidence from '@/components/AgentEvidence.vue'
import MarkdownRenderer from '@/components/MarkdownRenderer.vue'

const app = useAppStore()
const analysisStore = useAnalysisStore()
const toast = useToastStore()
const route = useRoute()
const router = useRouter()

const messages = ref<ChatMessage[]>([])
const conversations = ref<AgentConversation[]>([])
const conversationId = ref<string | null>(null)
const composer = ref('')
const streaming = ref(false)
const currentStatus = ref('')
const sessionMode = ref('local')
const suggestions = ref<string[]>([])
const loadingHistory = ref(false)
const booting = ref(true)
const mobileHistory = ref(false)
const uploading = ref(false)
const remoteConsent = ref(false)
const imageId = ref<string | null>(null)
const imagePreview = ref('')
const beijingDraft = ref<BeijingInputs | null>(null)
const activeCase = ref<BeijingInputs | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const textarea = ref<HTMLTextAreaElement | null>(null)
const messageList = ref<HTMLDivElement | null>(null)
const pinnedToLatest = ref(true)
const retryTurn = ref<{ assistantId: string; payload: AgentStreamPayload; preview: string } | null>(null)
let activeRequest: { controller: AbortController; assistantId: string; payload: AgentStreamPayload; preview: string; flush: () => void } | null = null
let historyVersion = 0
let listVersion = 0
let uploadVersion = 0
let disposed = false
let scrollScheduled = false

const beijingMode = computed(() => sessionMode.value.startsWith('beijing-') || (!conversationId.value && route.query.market === 'beijing'))
const activeRemote = computed(() => ['deepseek', 'beijing-deepseek'].includes(sessionMode.value))
const runModeLabel = computed(() => {
  if (!messages.value.length) return '等待发送'
  if (activeRemote.value) return 'DeepSeek 工具调用'
  if (sessionMode.value.endsWith('fallback')) return '远程不可用 · 本地回退'
  return '本地工作流'
})
const modeLabel = computed(() => beijingMode.value ? '北京历史证据工作流' : sessionMode.value === 'deepseek' ? 'DeepSeek Agent' : '本地规划器')
const modeDescription = computed(() => {
  if (beijingMode.value) return '历史成交 · 同期挂牌租金 · 知识库引用'
  if (sessionMode.value === 'deepseek') return 'DeepSeek Function Calling · 自主选择工具'
  if (configuredLLM.value) return '当前历史会话由本地规划器生成 · DeepSeek 已配置，可新建会话'
  return '确定性工具链 · 无密钥也可完整演示'
})
const activeTools = computed(() => messages.value.reduce((sum, msg) => sum + (msg.toolCalls?.length ?? 0), 0))
const activeCitations = computed(() => messages.value.reduce((sum, msg) => sum + (msg.citations?.length ?? 0), 0))
const tools = computed(() => app.meta?.tools ?? [])

const promptCards = markRaw([
  {
    icon: MapPin,
    kicker: 'BEIJING',
    title: '北京朝阳 90㎡ 两居，核对 2025 年历史参考',
    prompt: '回看北京朝阳区 90㎡ 2室房源在 2025年8月的成交区间和同期租赁参考。',
  },
  {
    icon: Building2,
    kicker: 'BUY OR WALK',
    title: '40 万美元预算，房价是否合理？',
    prompt: '我准备购买一套预算 40 万美元的房子，想了解房价是否合理，以及未来出租是否值得。',
  },
  {
    icon: Calculator,
    kicker: 'CASH FLOW',
    title: '首付与 DSCR 会怎样影响现金流？',
    prompt: '首付 25%、月租 3,200 美元，一套 68.5 万美元的房子 DSCR 和月现金流大概怎样？',
  },
  {
    icon: BookOpen,
    kicker: 'KNOWLEDGE',
    title: 'DSCR 和首付比例是什么关系？',
    prompt: '首付比例和 DSCR 有什么关系？请用知识库解释，并给出提高 DSCR 的方法。',
  },
  {
    icon: ScanEye,
    kicker: 'VISION BOUNDARY',
    title: '照片能判断结构安全吗？',
    prompt: '房屋照片能判断结构安全吗？图像分析可以看什么、不能看什么？',
  },
])

const toolIconMap: Record<string, Component> = {
  analyze_beijing_sale: Building2,
  compare_beijing_areas: Calculator,
  reference_beijing_rent: Calculator,
  predict_house_price: Building2,
  explain_house_price: Sparkles,
  analyze_market: MapPin,
  calculate_investment: Calculator,
  search_property_knowledge: BookOpen,
  analyze_house_image: ScanEye,
}
function toolIcon(name: string): Component {
  return toolIconMap[name] ?? Wrench
}

interface HistoryMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  mode?: string
  meta?: {
    beijing?: BeijingInputs | null
    provider_calls?: ChatMessage['providerCalls']
    composition?: ChatMessage['composition']
    ledger?: ChatMessage['ledger']
    audit?: ChatMessage['audit']
    citations?: Citation[]
    tools?: string[]
    tool_records?: {
      name: string
      label?: string
      arguments?: Record<string, unknown>
      summary?: string
      latency_ms?: number
      data?: Record<string, unknown>
      status?: AgentToolCall['status']
      error?: string
    }[]
  }
  created_at?: string
}

function makeId(): string {
  return typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`
}

function scheduleScroll() {
  if (scrollScheduled || !pinnedToLatest.value || disposed) return
  scrollScheduled = true
  requestAnimationFrame(() => {
    scrollScheduled = false
    if (messageList.value && pinnedToLatest.value) messageList.value.scrollTop = messageList.value.scrollHeight
  })
}

function trackScroll() {
  const panel = messageList.value
  if (panel) pinnedToLatest.value = panel.scrollHeight - panel.scrollTop - panel.clientHeight < 48
}

function goToLatest() {
  pinnedToLatest.value = true
  scheduleScroll()
}

watch(composer, () => {
  nextTick(() => {
    if (!textarea.value) return
    textarea.value.style.height = 'auto'
    textarea.value.style.height = `${Math.min(118, textarea.value.scrollHeight)}px`
  })
})

async function loadConversations() {
  const version = ++listVersion
  try {
    const data = await api.conversations()
    if (version === listVersion && !disposed) conversations.value = data.items
  } catch {
    /* silent: chat remains usable */
  }
}

async function loadConversation(id: string) {
  const version = ++historyVersion
  stop(false)
  resetAttachment()
  loadingHistory.value = true
  mobileHistory.value = false
  try {
    const data = (await api.conversation(id)) as { messages: HistoryMessage[] }
    if (version !== historyVersion || disposed) return
    conversationId.value = id
    const lastInput = data.messages.filter((item) => item.role === 'user').at(-1)?.meta?.beijing
    activeCase.value = lastInput?.district ? lastInput : null
    beijingDraft.value = null
    composer.value = ''
    retryTurn.value = null
    messages.value = data.messages.map((item) => ({
      id: item.id,
      role: item.role,
      content: item.content,
      mode: item.mode,
      createdAt: item.created_at,
      providerCalls: item.meta?.provider_calls,
      composition: item.meta?.composition,
      ledger: item.meta?.ledger,
      audit: item.meta?.audit,
      citations: item.meta?.citations ?? [],
      toolCalls: (item.meta?.tool_records ?? []).map((tool) => ({
        id: makeId(),
        name: tool.name,
        label: tool.label ?? tool.name,
        arguments: tool.arguments ?? {},
        reason: '来自会话历史记录',
        status: tool.status === 'error' ? 'error' : 'done',
        summary: tool.summary,
        latency_ms: tool.latency_ms,
        data: tool.data,
        error: tool.error,
      })),
      status: 'done',
    }))
    sessionMode.value = data.messages.filter((item) => item.mode && item.mode !== 'guardrail').at(-1)?.mode ?? 'local'
    suggestions.value = []
    persistConversationAddress(id)
    await nextTick()
    goToLatest()
  } catch (err) {
    if (version === historyVersion && !disposed) toast.push(err instanceof Error ? err.message : '无法载入会话', 'error')
  } finally {
    if (version === historyVersion) loadingHistory.value = false
  }
}

function newChat() {
  const keepBeijing = beijingMode.value
  historyVersion++
  loadingHistory.value = false
  stop(false)
  resetAttachment()
  messages.value = []
  activeCase.value = null
  conversationId.value = null
  suggestions.value = []
  retryTurn.value = null
  composer.value = ''
  beijingDraft.value = null
  sessionMode.value = configuredLLM.value ? 'deepseek' : 'local'
  pinnedToLatest.value = true
  mobileHistory.value = false
  void router.replace({ name: 'agent', query: keepBeijing ? { market: 'beijing' } : {} })
  nextTick(() => textarea.value?.focus())
}

function persistConversationAddress(id: string) {
  void router.replace({
    name: 'agent',
    query: { conversation: id, market: beijingMode.value ? 'beijing' : undefined },
  })
}

function findAssistant(id: string): ChatMessage | undefined {
  return messages.value.find((msg) => msg.id === id)
}

function updateAssistant(id: string, patch: Partial<ChatMessage>) {
  const assistant = findAssistant(id)
  if (assistant) Object.assign(assistant, patch)
  scheduleScroll()
}

function addToolCall(assistantId: string, call: Omit<AgentToolCall, 'id' | 'status'>) {
  const assistant = findAssistant(assistantId)
  if (!assistant) return
  if (!assistant.toolCalls) assistant.toolCalls = []
  assistant.toolCalls.push({ ...call, id: makeId(), status: 'running' })
  scheduleScroll()
}

function resolveToolCall(assistantId: string, name: string, patch: Partial<AgentToolCall>) {
  const assistant = findAssistant(assistantId)
  if (!assistant?.toolCalls) return
  const call = [...assistant.toolCalls].reverse().find((item) => item.name === name && item.status === 'running')
  if (call) Object.assign(call, patch)
  scheduleScroll()
}

async function send(prompt?: string) {
  if (streaming.value || loadingHistory.value || uploading.value || booting.value) return
  const text = (prompt ?? composer.value).trim()
  if (!text && !imageId.value) return
  if (text.length > 2000) {
    toast.push('单条消息请控制在 2,000 字以内', 'error')
    return
  }
  await runTurn({
    message: text || '请核对这张房源照片中的可见线索。',
    conversation_id: conversationId.value,
    image_id: imageId.value,
    beijing: beijingDraft.value,
    market: beijingMode.value ? 'beijing' : undefined,
  }, imagePreview.value)
}

async function runTurn(payload: AgentStreamPayload, preview: string) {
  if (activeRequest || disposed || loadingHistory.value || uploading.value || booting.value) return
  const userMessage: ChatMessage = {
    id: makeId(),
    role: 'user',
    content: payload.message,
    createdAt: new Date().toISOString(),
    imagePreview: preview || undefined,
    status: 'done',
  }
  const assistantMessage: ChatMessage = {
    id: makeId(),
    role: 'assistant',
    content: '',
    createdAt: new Date().toISOString(),
    toolCalls: [],
    citations: [],
    status: 'streaming',
  }
  messages.value.push(userMessage, assistantMessage)
  composer.value = ''
  resetAttachment()
  suggestions.value = []
  retryTurn.value = null
  currentStatus.value = '正在建立分析会话'
  streaming.value = true
  const assistantId = assistantMessage.id
  let pending = ''
  let flushTimer: number | undefined
  const request = {
    controller: new AbortController(), assistantId, payload, preview,
    flush() {
      if (flushTimer !== undefined) window.clearTimeout(flushTimer)
      flushTimer = undefined
      const assistant = findAssistant(assistantId)
      if (assistant && pending) assistant.content += pending
      pending = ''
      scheduleScroll()
    },
  }
  activeRequest = request
  const isCurrent = () => activeRequest === request && !disposed
  goToLatest()

  try {
    await streamAgent(
      payload,
      {
        onMeta: (data) => {
          if (!isCurrent()) return
          activeCase.value = data.beijing ?? null
          conversationId.value = data.conversation_id
          if (data.mode !== 'guardrail') sessionMode.value = data.mode
          if ((data.guard?.redactions ?? 0) > 0) {
            toast.push(`为保护隐私，已在分析前脱敏 ${data.guard.redactions} 处联系方式或敏感信息`, 'info')
          }
          if (data.guard?.severity === 'blocked' || data.guard?.severity === 'high') {
            currentStatus.value = '安全策略正在检查这次请求'
          }
        },
        onStatus: (data) => {
          if (!isCurrent()) return
          if (typeof data.mode === 'string' && data.mode !== 'guardrail') sessionMode.value = data.mode
          currentStatus.value = data.label
        },
        onToolCall: (data) => {
          if (!isCurrent()) return
          addToolCall(assistantId, {
            name: data.name,
            label: data.label,
            arguments: data.arguments,
            reason: data.reason,
          })
          currentStatus.value = `正在执行：${data.label}`
        },
        onToolResult: (data) => {
          if (!isCurrent()) return
          resolveToolCall(assistantId, data.name, {
            status: 'done',
            summary: data.summary,
            latency_ms: data.latency_ms,
            data: data.data,
          })
        },
        onToolError: (data) => {
          if (!isCurrent()) return
          resolveToolCall(assistantId, data.name, { status: 'error', error: data.message })
        },
        onToken: (chunk) => {
          if (!isCurrent()) return
          pending += chunk
          if (flushTimer === undefined) flushTimer = window.setTimeout(request.flush, 55)
          currentStatus.value = ''
        },
        onCitations: (citations) => {
          if (!isCurrent()) return
          updateAssistant(assistantId, { citations })
        },
        onDone: (data) => {
          if (!isCurrent()) return
          request.flush()
          updateAssistant(assistantId, {
            status: 'done', mode: data.mode, composition: data.composition ?? undefined,
            providerCalls: data.provider_calls, ledger: data.ledger ?? undefined,
            audit: data.audit ?? undefined,
          })
          if (data.mode !== 'guardrail') sessionMode.value = data.mode
          conversationId.value = data.conversation_id
          if (data.mode !== 'guardrail') beijingDraft.value = null
          suggestions.value = data.suggestions ?? []
          currentStatus.value = ''
          persistConversationAddress(data.conversation_id)
          void loadConversations()
        },
      },
      request.controller.signal,
    )
  } catch (err) {
    if (!isCurrent()) return
    request.flush()
    const interrupted = err instanceof AgentStreamInterruptedError
    const message = err instanceof Error ? err.message : '分析请求失败，请重试。'
    markUnfinished(assistantId, interrupted ? 'interrupted' : 'error', message)
    retryTurn.value = { assistantId, payload, preview }
  } finally {
    if (isCurrent()) {
      streaming.value = false
      activeRequest = null
      currentStatus.value = ''
    }
  }
}

function markUnfinished(assistantId: string, status: 'interrupted' | 'canceled' | 'error', detail: string) {
  const assistant = findAssistant(assistantId)
  if (!assistant || assistant.status === 'done') return
  for (const call of assistant.toolCalls ?? []) {
    if (call.status === 'running') Object.assign(call, { status: 'error', error: '本轮未收到执行结果' })
  }
  updateAssistant(assistantId, { status, statusDetail: detail })
}

function stop(keepRetry = true) {
  const request = activeRequest
  if (!request) return
  request.flush()
  activeRequest = null
  request.controller.abort()
  const assistant = findAssistant(request.assistantId)
  if (assistant?.status === 'streaming') {
    markUnfinished(request.assistantId, 'canceled', '已停止此轮分析。已取得的证据仍可查看。')
    if (keepRetry) retryTurn.value = { assistantId: request.assistantId, payload: request.payload, preview: request.preview }
  }
  streaming.value = false
  currentStatus.value = ''
}

function resend() {
  const turn = retryTurn.value
  if (turn) void runTurn({ ...turn.payload, conversation_id: conversationId.value }, turn.preview)
}

function jumpToEvidence(id: string, prefix: 'tools' | 'citations', index?: number) {
  pinnedToLatest.value = false
  const target = document.getElementById(index ? `source-${id}-${index}` : `${prefix}-${id}`)
  target?.focus({ preventScroll: true })
  target?.scrollIntoView({ block: 'start' })
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    send()
  }
}

function chooseFile() {
  fileInput.value?.click()
}

async function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file) await uploadPhoto(() => Promise.resolve(file))
}

async function useExamplePhoto() {
  await uploadPhoto(async () => {
    const response = await fetch('/demo/interior.jpg')
    if (!response.ok) throw new Error('演示照片暂不可用。')
    return new File([await response.blob()], 'housemind-demo.jpg', { type: 'image/jpeg' })
  })
}

async function uploadPhoto(loadFile: () => Promise<File>) {
  if (uploading.value || streaming.value || loadingHistory.value || booting.value) return
  uploading.value = true
  const version = ++uploadVersion
  const consent = remoteConsent.value
  remoteConsent.value = false
  try {
    const file = await loadFile()
    if (version !== uploadVersion || disposed) return
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) throw new Error('仅支持 JPG、PNG、WebP 图片')
    if (file.size > 8 * 1024 * 1024) throw new Error('图片大小不能超过 8 MB')
    const result = await api.uploadImage(file, consent)
    if (version !== uploadVersion || disposed) return
    imageId.value = result.image_id
    imagePreview.value = apiAssetUrl(result.thumbnail_url)
    toast.push('照片已上传，可随本轮问题发送。', 'success')
  } catch (err) {
    if (version === uploadVersion && !disposed) toast.push(err instanceof Error ? err.message : '图片上传失败', 'error')
  } finally {
    if (version === uploadVersion) uploading.value = false
  }
}

function clearImage() {
  imageId.value = null
  imagePreview.value = ''
}

function resetAttachment() {
  uploadVersion++
  uploading.value = false
  remoteConsent.value = false
  clearImage()
}

const configuredLLM = computed(() => app.meta?.mode.llm === 'deepseek')

onMounted(async () => {
  await app.load()
  if (disposed) return
  booting.value = false
  void loadConversations()
  const conversation = route.query.conversation
  if (typeof conversation === 'string' && conversation) {
    await loadConversation(conversation)
  } else if (route.query.market === 'beijing' && analysisStore.beijing) {
    beijingDraft.value = analysisStore.beijing
    analysisStore.beijing = null
    const { district, business, community, month, area_sqm, rooms } = beijingDraft.value
    const location = [district, business, community].filter(Boolean).join(' · ')
    const other = analysisStore.compareArea
    analysisStore.compareArea = null
    composer.value = other === null
      ? `请核对北京 ${location}这套 ${area_sqm}㎡、${rooms} 室房源在 ${month} 的历史估值、TreeSHAP 和同期租赁证据。`
      : `只改面积，比较 ${area_sqm}㎡ 和 ${other}㎡ 的历史估值、区间和可比成交，说明差额与依据。保留原房源。`
  }
  const image = route.query.image
  if (typeof image === 'string' && image) {
    imageId.value = image
    imagePreview.value = analysisStore.vision?.image_id === image
      ? apiAssetUrl(analysisStore.vision.image_url)
      : apiAssetUrl(`/api/vision/images/${encodeURIComponent(image)}`)
  }
  nextTick(() => textarea.value?.focus())
})

watch(() => route.query.conversation, (id) => {
  if (route.name === 'agent' && typeof id === 'string' && id !== conversationId.value) void loadConversation(id)
})

onBeforeUnmount(() => {
  disposed = true
  historyVersion++
  uploadVersion++
  stop(false)
})

function toolDescription(name: string): string {
  const fallback: Record<string, string> = {
    predict_house_price: 'XGBoost 估值与 80% 参考区间',
    explain_house_price: 'TreeSHAP 价格归因与反事实',
    analyze_market: '邮编市场、趋势与稀缺属性',
    calculate_investment: 'NOI、DSCR、现金流与 IRR',
    search_property_knowledge: '混合检索知识库并返回引用',
    analyze_house_image: '读取已上传图片的分析结果',
  }
  return (app.meta as Meta | null)?.tools.find((tool) => tool.name === name)?.description ?? fallback[name] ?? '业务工具'
}
</script>

<template>
  <div class="page agent-page">
    <PageHeader
      eyebrow="AGENT WORKSPACE / 04"
      title="把问题交给一个<em>会用工具</em>的 Agent。"
      :lede="beijingMode
        ? '查看北京历史成交估值、可比组、同期租赁监测与知识库来源。'
        : configuredLLM
        ? 'DeepSeek 负责理解与规划，六个确定性工具负责估值、解释、市场、投资、知识与图像。每一步工具调用都实时展示。'
        : '当前未配置 DeepSeek 密钥，Agent 运行在透明本地规划模式：同样的 SSE 事件流、同样的六个真实工具，不假装成大模型。'"
    >
      <template #actions>
        <button class="btn btn-ghost" @click="mobileHistory = true"><History :size="14" /> 历史会话</button>
        <button class="btn btn-primary" @click="newChat"><MessageSquarePlus :size="14" /> 新对话</button>
      </template>
    </PageHeader>

    <div class="agent-shell">
      <aside class="conversation-panel" :class="{ open: mobileHistory }">
        <div class="panel-top">
          <span class="panel-label">RECENT THREADS</span>
          <button class="icon-btn panel-close" aria-label="关闭历史" @click="mobileHistory = false"><X :size="16" /></button>
        </div>
        <button class="new-thread" @click="newChat">
          <MessageSquarePlus :size="14" />
          新建分析会话
        </button>
        <div class="conversation-list">
          <button
            v-for="item in conversations"
            :key="item.id"
            class="conversation-item"
            :class="{ active: item.id === conversationId }"
            @click="loadConversation(item.id)"
          >
            <span class="conv-title">{{ item.title }}</span>
            <span class="conv-meta">{{ dateCN(item.updated_at) }} · {{ item.mode.startsWith('beijing-') ? '北京历史' : item.mode === 'deepseek' ? 'DeepSeek' : '本地' }}</span>
          </button>
          <div v-if="!conversations.length" class="conversation-empty">
            还没有历史会话。<br />从一个真实问题开始。
          </div>
          <div v-if="loadingHistory" class="history-loading"><span class="spinner" /> 载入会话</div>
        </div>
        <div class="panel-foot">
          <div class="storage-note"><ShieldCheck :size="12" /> 会话存储于本地 SQLite</div>
          <div class="storage-sub">服务端持久化 · 刷新不丢失</div>
        </div>
      </aside>

      <section class="chat-shell">
        <header class="chat-head">
          <div class="advisor">
            <div class="advisor-avatar"><span>HM</span></div>
            <div class="advisor-copy">
              <div class="advisor-name">HouseMind Advisor <span class="advisor-verified">AI</span></div>
              <div class="advisor-status"><i :class="{ live: activeRemote }" />{{ modeLabel }} · {{ modeDescription }}</div>
            </div>
          </div>
          <div class="chat-head-actions">
            <span class="badge" :class="activeRemote ? 'badge-sage' : 'badge-gold'">{{ runModeLabel }}</span>
            <RouterLink to="/knowledge" class="head-link">知识库 <ChevronRight :size="12" /></RouterLink>
          </div>
        </header>

        <div ref="messageList" class="message-list" aria-label="会话消息" @scroll.passive="trackScroll">
          <div v-if="!messages.length" class="agent-empty">
            <div class="empty-emblem">
              <div class="emblem-ring" />
              <div class="emblem-core"><Sparkles :size="22" /></div>
              <span class="emblem-orbit one" /><span class="emblem-orbit two" />
            </div>
            <h2>今天想弄清楚<em>哪套房子</em>？</h2>
            <p v-if="beijingMode">带入北京房源后，可以查历史成交、调整租金假设、核对知识来源或上传看房照片。</p>
            <p v-else>描述房源、投资假设或资料问题，工具轨迹会标明本轮使用的数据和来源。</p>
            <div v-if="!beijingMode" class="prompt-grid">
              <button v-for="card in promptCards" :key="card.title" class="prompt-card" :disabled="loadingHistory || booting" @click="send(card.prompt)">
                <div class="prompt-icon"><component :is="card.icon" :size="17" /></div>
                <div class="prompt-copy">
                  <span class="prompt-kicker">{{ card.kicker }}</span>
                  <strong>{{ card.title }}</strong>
                </div>
                <ArrowUp :size="14" class="prompt-arrow" />
              </button>
            </div>
            <RouterLink v-else-if="!beijingDraft" to="/beijing" class="btn btn-ghost btn-small mt-16">填写北京房源条件</RouterLink>
            <div class="empty-foot">
              <Wrench :size="12" /> 打开工具轨迹或引用，核对本轮结果
            </div>
          </div>

          <template v-for="message in messages" :key="message.id">
            <div v-if="message.role === 'user'" class="message user-message">
              <div class="user-body">
                <div class="message-meta user-meta">
                  <span>YOU</span><span>{{ timeCN(message.createdAt) }}</span>
                </div>
                <div class="user-bubble">
                  <img v-if="message.imagePreview" :src="message.imagePreview" alt="用户上传的房屋图片" class="user-image" />
                  <p>{{ message.content }}</p>
                </div>
              </div>
            </div>

            <div v-else class="message assistant-message">
              <div class="assistant-avatar"><span>HM</span></div>
              <div class="assistant-body">
                <div class="message-meta">
                  <span>HOUSEMIND ADVISOR</span>
                  <span v-if="message.mode" class="meta-mode">{{ message.mode.includes('deepseek') ? 'DEEPSEEK' : message.mode.endsWith('fallback') ? '本地回退' : '本地' }}</span>
                  <span>{{ timeCN(message.createdAt) }}</span>
                </div>

                <div v-if="message.content" class="answer-card">
                  <MarkdownRenderer
                    :content="message.content" :citation-indices="message.citations?.map((item) => item.index)"
                    @cite="jumpToEvidence(message.id, 'citations', $event)"
                  />
                  <span v-if="message.status === 'streaming'" class="typing-cursor" />
                  <div v-if="message.status !== 'streaming'" class="answer-evidence">
                    <button v-if="message.toolCalls?.length" type="button" class="btn btn-ghost btn-small" @click="jumpToEvidence(message.id, 'tools')">
                      <Wrench :size="14" /> 工具与数据
                    </button>
                    <button v-if="message.citations?.length" type="button" class="btn btn-ghost btn-small" @click="jumpToEvidence(message.id, 'citations')">
                      <BookOpen :size="14" /> 引用原文
                    </button>
                  </div>
                </div>

                <div v-if="message.status === 'streaming' && !message.content && !message.toolCalls?.length" class="thinking" role="status">
                  <span class="thinking-dots"><i /><i /><i /></span>
                  <span>{{ currentStatus || '正在理解你的问题' }}</span>
                </div>

                <div v-else-if="message.status === 'streaming' && !message.content && message.toolCalls?.length" class="thinking small" role="status">
                  <span class="spinner" />
                  <span>{{ currentStatus || '正在综合工具结果' }}</span>
                </div>

                <AgentEvidence :message="message" />

                <div v-if="message.statusDetail" class="answer-error" role="status">
                  <X :size="16" />
                  <span>{{ message.statusDetail }}</span>
                  <button v-if="retryTurn?.assistantId === message.id" type="button" class="btn btn-ghost btn-small" :disabled="streaming || loadingHistory" @click="resend">重试此轮</button>
                </div>
              </div>
            </div>
          </template>

          <div v-if="suggestions.length && !streaming" class="followups">
            <span class="followups-label">继续追问</span>
            <button v-for="suggestion in suggestions" :key="suggestion" @click="send(suggestion)">
              {{ suggestion }} <ArrowUp :size="11" />
            </button>
          </div>
        </div>

        <div class="composer-zone">
          <button v-if="!pinnedToLatest" type="button" class="btn btn-ghost btn-small go-latest" @click="goToLatest">回到最新消息</button>
          <button v-if="beijingMode && !imagePreview" type="button" class="btn btn-ghost btn-small sample-photo" :disabled="uploading || streaming || loadingHistory || booting" @click="useExamplePhoto">
            <ImagePlus :size="14" /> 添加演示照片
          </button>
          <button v-if="configuredLLM && beijingMode && (beijingDraft || activeCase) && !imagePreview"
            type="button" class="btn btn-ghost btn-small" :disabled="uploading || streaming || loadingHistory || booting"
            @click="composer = '这套房该先核对哪一项？'">逐步核验此房源</button>
          <div v-if="beijingDraft" class="attachment-preview">
            <MapPin :size="16" />
            <div><strong>北京房源条件已带入</strong><small>{{ beijingDraft.district }} · {{ beijingDraft.area_sqm }}㎡ · {{ beijingDraft.month }}</small></div>
            <button aria-label="移除房源条件" @click="beijingDraft = null"><X :size="14" /></button>
          </div>
          <p v-else-if="beijingMode && activeCase" class="active-case" role="status">
            <MapPin :size="13" aria-hidden="true" />
            {{ [activeCase.district, activeCase.business, activeCase.community].filter(Boolean).join(' · ') }}
            · {{ activeCase.area_sqm }}㎡ · {{ activeCase.rooms }} 室 · {{ activeCase.month }}
            · {{ activeCase.monthly_rent_cny === null ? '按全市挂牌均值换算' : '自填月租 ' + activeCase.monthly_rent_cny.toLocaleString('zh-CN') + ' 元' }}
          </p>
          <div v-if="imagePreview" class="attachment-preview">
            <img :src="imagePreview" alt="待发送的房屋图片" />
            <div>
              <strong>图片已就绪</strong>
              <small>Agent 会调用图像分析工具，仅描述可见特征</small>
            </div>
            <button aria-label="移除图片" @click="clearImage"><X :size="14" /></button>
          </div>
          <div class="composer" :class="{ busy: streaming }">
            <textarea
              ref="textarea"
              v-model="composer"
              rows="1"
              :placeholder="streaming ? 'Agent 正在回答…' : '描述一套房、一个投资假设，或一个房产概念…'"
              :disabled="streaming || loadingHistory || booting"
              aria-label="输入问题"
              @keydown="onKeydown"
            />
            <div class="composer-bar">
              <div class="composer-left">
                <button class="composer-icon" type="button" title="上传房源照片" aria-label="上传房源照片" :disabled="uploading || streaming || loadingHistory || booting" @click="chooseFile">
                  <span v-if="uploading" class="spinner" />
                  <ImagePlus v-else :size="16" />
                </button>
                <input ref="fileInput" type="file" accept="image/jpeg,image/png,image/webp" class="sr-only" @change="onFileChange" />
                <label class="photo-consent">
                  <input v-model="remoteConsent" type="checkbox" :disabled="!app.meta?.mode.vision_model || uploading || streaming || loadingHistory" />
                  <span>{{ app.meta?.mode.vision_model ? '仅下一张发往 ' + app.meta.mode.vision_model : '本地照片分析' }}</span>
                </label>
              </div>
              <div class="composer-right">
                <button v-if="streaming" class="send-btn stop" title="停止生成" aria-label="停止生成" @click="stop()"><Square :size="14" /></button>
                <button v-else class="send-btn" title="发送" aria-label="发送" :disabled="(!composer.trim() && !imageId) || uploading || loadingHistory || booting" @click="send()">
                  <Send :size="14" />
                </button>
              </div>
            </div>
          </div>
          <div class="composer-legal">
            <ShieldCheck :size="10" />
            <span>照片默认由本站分析，仅用于可见线索。请避开人脸、住址和证件。</span>
            <span class="composer-mode">{{ runModeLabel }}</span>
          </div>
        </div>
      </section>

      <aside class="context-panel">
        <div class="context-block">
          <div class="context-label">THIS SESSION</div>
          <div class="session-mode">
            <div class="mode-orb"><Bot :size="16" /></div>
            <div><strong>{{ modeLabel }}</strong><small>{{ beijingMode ? '成交 · 租金 · RAG' : configuredLLM ? 'Function Calling' : 'Deterministic planner' }}</small></div>
          </div>
          <div class="session-stats">
            <div><span>工具调用</span><strong>{{ activeTools }}</strong></div>
            <div><span>引用来源</span><strong>{{ activeCitations }}</strong></div>
            <div><span>会话轮次</span><strong>{{ messages.filter((m) => m.role === 'user').length }}</strong></div>
          </div>
        </div>

        <div v-if="!beijingMode" class="context-block">
          <div class="context-label">TOOLBELT / {{ tools.length || 6 }}</div>
          <div class="tool-list">
            <div v-for="tool in tools" :key="tool.name" class="tool-row">
              <div class="tool-row-icon"><component :is="toolIcon(tool.name)" :size="13" /></div>
              <div><strong>{{ tool.label }}</strong><small>{{ toolDescription(tool.name) }}</small></div>
            </div>
            <template v-if="!tools.length">
              <div v-for="name in Object.keys(toolIconMap)" :key="name" class="tool-row">
                <div class="tool-row-icon"><component :is="toolIcon(name)" :size="13" /></div>
                <div><strong>{{ name }}</strong><small>{{ toolDescription(name) }}</small></div>
              </div>
            </template>
          </div>
        </div>

        <div class="context-block guard-block">
          <div class="context-label">GUARDRAILS</div>
          <div class="guard-row"><ShieldCheck :size="12" /><span>提示词注入与越权检测</span></div>
          <div class="guard-row"><ShieldCheck :size="12" /><span>输出清洗与 PII 脱敏</span></div>
          <div class="guard-row"><ShieldCheck :size="12" /><span>30 次 / 分钟速率限制</span></div>
          <p>Agent 不替代房屋检查、法律意见或正式评估。</p>
        </div>
      </aside>
    </div>
    <div v-if="mobileHistory" class="mobile-scrim" @click="mobileHistory = false" />
  </div>
</template>

<style scoped>
.agent-page .page-head { padding-bottom: 18px; margin-bottom: 17px; }
.agent-shell { display: grid; grid-template-columns: 205px minmax(0, 1fr) 238px; gap: 13px; height: clamp(580px, calc(100vh - 267px), 850px); }
.conversation-panel, .context-panel, .chat-shell { border: 1px solid var(--line); background: #ffffff; border-radius: 10px; min-height: 0; }
.conversation-panel { display: flex; flex-direction: column; padding: 15px 11px 11px; }
.panel-top { display: flex; justify-content: space-between; align-items: center; padding: 0 3px 9px; }
.panel-label { font-size: 7px; letter-spacing: .18em; color: var(--muted); }
.panel-close { display: none; }
.new-thread { display: flex; align-items: center; justify-content: center; gap: 6px; height: 33px; border: 1px solid var(--ink); background: var(--ink); color: var(--paper); border-radius: 7px; font-size: 9px; font-weight: 600; transition: background .2s; }
.new-thread:hover { background: #1c3a30; }
.conversation-list { flex: 1; overflow-y: auto; margin: 10px -3px 0; padding: 0 3px; display: flex; flex-direction: column; gap: 1px; }
.conversation-item { display: flex; flex-direction: column; gap: 3px; border: 0; background: transparent; text-align: left; padding: 8px 7px; border-radius: 7px; border-left: 2px solid transparent; }
.conversation-item:hover { background: rgba(15,23,42,.04); }
.conversation-item.active { background: rgba(29,90,150,.1); border-left-color: var(--gold); }
.conv-title { font-size: 8.5px; line-height: 1.4; font-weight: 650; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.conv-meta { font-size: 7px; color: var(--muted-light); }
.conversation-empty { padding: 16px 7px; font-size: 8.5px; line-height: 1.7; color: var(--muted); }
.history-loading { display: flex; align-items: center; gap: 6px; padding: 9px; font-size: 8px; color: var(--muted); }
.panel-foot { border-top: 1px solid var(--line-soft); padding: 9px 3px 0; margin-top: 8px; }
.storage-note { display: flex; align-items: center; gap: 4px; font-size: 7px; color: var(--muted); }
.storage-note svg { color: var(--sage); }
.storage-sub { font-size: 6.5px; color: var(--muted-light); margin-top: 2px; padding-left: 16px; }

.chat-shell { display: flex; flex-direction: column; overflow: hidden; background: #ffffff; }
.chat-head { display: flex; justify-content: space-between; align-items: center; gap: 14px; padding: 12px 17px; border-bottom: 1px solid var(--line); flex: 0 0 auto; }
.advisor { display: flex; align-items: center; gap: 9px; min-width: 0; }
.advisor-avatar, .assistant-avatar { width: 31px; height: 31px; border-radius: 50%; background: var(--ink); color: var(--gold-light); display: grid; place-items: center; font-family: var(--font-serif); font-size: 10px; letter-spacing: .04em; flex: 0 0 auto; }
.advisor-name { font-size: 10px; font-weight: 680; letter-spacing: .02em; display: flex; align-items: center; gap: 5px; }
.advisor-verified { font-size: 6px; background: var(--gold); color: #fff; padding: 1px 3px; border-radius: 6px; }
.advisor-status { display: flex; align-items: center; gap: 4px; font-size: 7.5px; color: var(--muted); margin-top: 2px; }
.advisor-status i { width: 4px; height: 4px; border-radius: 50%; background: var(--gold); }
.advisor-status i.live { background: var(--positive); }
.chat-head-actions { display: flex; align-items: center; gap: 9px; }
.head-link { display: inline-flex; align-items: center; gap: 2px; font-size: 8px; color: var(--muted); text-decoration: none; }
.head-link:hover { color: var(--ink); }

.message-list { flex: 1; overflow-y: auto; padding: 20px 22px 9px; scroll-behavior: smooth; }
.message { display: flex; gap: 9px; margin-bottom: 21px; }
.user-message { justify-content: flex-end; }
.user-body { max-width: 78%; display: flex; flex-direction: column; align-items: flex-end; }
.message-meta { display: flex; align-items: center; gap: 7px; font-size: 6.5px; letter-spacing: .12em; color: var(--muted-light); margin-bottom: 5px; }
.user-meta { justify-content: flex-end; }
.meta-mode { color: var(--gold); }
.user-bubble { background: var(--ink); color: var(--paper); padding: 10px 14px; border-radius: 10px 2px 10px 10px; }
.user-bubble p { font-size: 11.5px; line-height: 1.7; white-space: pre-wrap; }
.user-image { max-width: 260px; max-height: 180px; display: block; border-radius: 8px; margin-bottom: 8px; object-fit: cover; }
.assistant-message { align-items: flex-start; }
.assistant-avatar { margin-top: 2px; width: 27px; height: 27px; font-size: 8.5px; }
.assistant-body { min-width: 0; flex: 1; max-width: 810px; }
.answer-card { background: #ffffff; border: 1px solid var(--line); border-radius: 6px 9px 9px 9px; padding: 14px 16px; box-shadow: 0 1px 0 rgba(255,255,255,.7) inset; }
.typing-cursor { display: inline-block; width: 5px; height: 13px; background: var(--gold); vertical-align: text-bottom; margin-left: 2px; animation: blink 0.9s step-end infinite; }
@keyframes blink { 50% { opacity: 0; } }
.thinking { display: flex; align-items: center; gap: 8px; padding: 12px 14px; border: 1px solid var(--line); background: #ffffff; border-radius: 6px 9px 9px 9px; font-size: 8.5px; color: var(--muted); }
.thinking.small { border: 0; background: transparent; padding: 5px 2px; }
.thinking-dots { display: inline-flex; gap: 3px; }
.thinking-dots i { width: 4px; height: 4px; border-radius: 50%; background: var(--gold); animation: bounce 1.1s infinite; }
.thinking-dots i:nth-child(2) { animation-delay: .15s; }
.thinking-dots i:nth-child(3) { animation-delay: .3s; }
@keyframes bounce { 0%,60%,100% { transform: translateY(0); opacity: .45; } 30% { transform: translateY(-3px); opacity: 1; } }
.answer-error { display: flex; align-items: center; gap: 4px; margin-top: 7px; font-size: 8px; color: var(--negative); }

.active-case { margin: 0 0 7px; color: var(--ink-soft); font-size: 12px; line-height: 1.6; overflow-wrap: anywhere; }
.active-case svg { vertical-align: text-bottom; color: var(--gold); }

.agent-empty { display: flex; flex-direction: column; align-items: center; text-align: center; padding: 12px 20px 10px; }
.empty-emblem { position: relative; width: 70px; height: 70px; display: grid; place-items: center; margin-bottom: 15px; }
.emblem-ring { position: absolute; inset: 0; border: 1px solid var(--line); border-radius: 50%; }
.emblem-core { width: 41px; height: 41px; background: var(--ink); color: var(--gold-light); border-radius: 50%; display: grid; place-items: center; }
.emblem-orbit { position: absolute; width: 3px; height: 3px; border-radius: 50%; background: var(--gold); }
.emblem-orbit.one { top: 10px; right: 12px; }
.emblem-orbit.two { bottom: 12px; left: 9px; background: var(--sage); }
.agent-empty h2 { font-family: var(--font-serif); font-size: 29px; font-weight: 650; letter-spacing: -.03em; margin-top: 8px; }
.agent-empty h2 em { color: var(--gold); font-weight: 380; }
.agent-empty > p { max-width: 530px; font-size: 9.5px; line-height: 1.75; color: var(--muted); margin-top: 7px; }
.prompt-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; width: 100%; max-width: 600px; margin-top: 18px; }
.prompt-card { display: flex; align-items: center; gap: 9px; text-align: left; border: 1px solid var(--line); background: #ffffff; border-radius: 7px; padding: 10px; transition: border-color .2s, background .2s, transform .2s; }
.prompt-card:hover { border-color: var(--gold); background: var(--paper-2); transform: translateY(-1px); }
.prompt-icon { width: 28px; height: 28px; border-radius: 7px; background: rgba(29,90,150,.09); color: var(--gold); display: grid; place-items: center; flex: 0 0 auto; }
.prompt-copy { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.prompt-kicker { font-size: 6px; letter-spacing: .14em; color: var(--muted-light); }
.prompt-copy strong { font-size: 8.5px; font-weight: 600; line-height: 1.45; }
.prompt-arrow { margin-left: auto; color: var(--muted-light); transform: rotate(45deg); flex: 0 0 auto; }
.empty-foot { display: flex; align-items: center; gap: 5px; margin-top: 17px; font-size: 7px; color: var(--muted-light); }

.followups { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; padding: 0 0 10px 36px; }
.followups-label { font-size: 7px; letter-spacing: .1em; color: var(--muted-light); width: 100%; margin-bottom: 1px; }
.followups button { display: inline-flex; align-items: center; gap: 4px; border: 1px solid var(--line); background: transparent; border-radius: 99px; padding: 5px 9px; font-size: 7.5px; color: var(--muted); }
.followups button:hover { border-color: var(--gold); color: var(--ink); }
.followups button svg { transform: rotate(45deg); }

.composer-zone { flex: 0 0 auto; padding: 6px 15px 10px; border-top: 1px solid var(--line-soft); background: #ffffff; }
.attachment-preview { display: flex; align-items: center; gap: 8px; border: 1px solid var(--line); background: var(--paper-2); padding: 6px; border-radius: 7px; margin-bottom: 6px; }
.attachment-preview img { width: 36px; height: 30px; object-fit: cover; border-radius: 6px; }
.attachment-preview div { display: flex; flex-direction: column; flex: 1; gap: 1px; }
.attachment-preview strong { font-size: 8px; }
.attachment-preview small { font-size: 7px; color: var(--muted); }
.attachment-preview button { border: 0; background: transparent; color: var(--muted); }
.composer { border: 1px solid var(--line); border-radius: 8px; background: var(--paper-2); padding: 8px 9px 6px; transition: border-color .2s, box-shadow .2s; }
.composer:focus-within { border-color: var(--gold); box-shadow: 0 0 0 3px rgba(29,90,150,.08); }
.composer.busy { background: #f1f5f9; }
.composer textarea { width: 100%; border: 0; outline: 0; background: transparent; resize: none; min-height: 23px; height: 23px; max-height: 118px; font-size: 11px; line-height: 1.65; padding: 1px 2px; }
.composer textarea::placeholder { color: var(--muted-light); }
.composer-bar { display: flex; justify-content: space-between; align-items: center; margin-top: 2px; }
.composer-left { display: flex; align-items: center; gap: 8px; }
.composer-icon { border: 0; background: transparent; color: var(--muted); width: 25px; height: 25px; display: grid; place-items: center; border-radius: 7px; }
.composer-icon:hover { background: rgba(15,23,42,.05); color: var(--ink); }
.composer-hint { font-size: 6.5px; color: var(--muted-light); }
.send-btn { width: 27px; height: 27px; border-radius: 7px; background: var(--ink); color: var(--paper); display: grid; place-items: center; }
.send-btn:disabled { opacity: .35; cursor: not-allowed; }
.send-btn.stop { background: var(--clay); }
.composer-legal { display: flex; align-items: center; gap: 4px; margin-top: 5px; font-size: 6.5px; color: var(--muted-light); }
.composer-legal svg { color: var(--sage); flex: 0 0 auto; }
.composer-mode { margin-left: auto; white-space: nowrap; }

.context-panel { padding: 14px 12px; overflow-y: auto; }
.context-block { padding-bottom: 14px; margin-bottom: 14px; border-bottom: 1px solid var(--line-soft); }
.context-block:last-child { border-bottom: 0; margin-bottom: 0; padding-bottom: 0; }
.context-label { font-size: 6.5px; letter-spacing: .16em; color: var(--muted); margin-bottom: 9px; }
.session-mode { display: flex; align-items: center; gap: 8px; }
.mode-orb { width: 30px; height: 30px; border-radius: 50%; background: var(--ink); color: var(--gold-light); display: grid; place-items: center; flex: 0 0 auto; }
.session-mode div:last-child { display: flex; flex-direction: column; gap: 1px; }
.session-mode strong { font-size: 8.5px; font-weight: 650; }
.session-mode small { font-size: 7px; color: var(--muted-light); }
.session-stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 5px; margin-top: 11px; }
.session-stats div { display: flex; flex-direction: column; gap: 1px; }
.session-stats span { font-size: 6.5px; color: var(--muted); }
.session-stats strong { font-family: var(--font-serif); font-size: 17px; font-weight: 650; }
.tool-list { display: flex; flex-direction: column; gap: 9px; }
.tool-row { display: flex; gap: 7px; align-items: flex-start; }
.tool-row-icon { width: 21px; height: 21px; border: 1px solid var(--line); border-radius: 7px; display: grid; place-items: center; color: var(--gold); flex: 0 0 auto; }
.tool-row div:last-child { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.tool-row strong { font-size: 7.5px; font-weight: 650; }
.tool-row small { font-size: 6.5px; line-height: 1.45; color: var(--muted-light); }
.guard-row { display: flex; align-items: center; gap: 5px; font-size: 7px; color: var(--muted); padding: 3px 0; }
.guard-row svg { color: var(--sage); flex: 0 0 auto; }
.guard-block p { margin-top: 7px; font-size: 6.5px; line-height: 1.6; color: var(--muted-light); padding-top: 7px; border-top: 1px solid var(--line-soft); }
.mobile-scrim { display: none; }

@media (max-width: 1380px) {
  .agent-shell { grid-template-columns: 195px minmax(0, 1fr) 218px; }
  .context-panel { padding: 13px 10px; }
}
@media (max-width: 1240px) {
  .agent-shell { grid-template-columns: 195px minmax(0, 1fr); }
  .context-panel { display: none; }
}
@media (max-width: 900px) {
  .agent-shell { grid-template-columns: 1fr; height: clamp(570px, calc(100vh - 240px), 780px); }
  .conversation-panel { display: none; position: fixed; left: 12px; top: 82px; bottom: 18px; width: 260px; z-index: 70; box-shadow: 0 24px 60px rgba(15,23,42,.22); background: var(--paper-2); }
  .conversation-panel.open { display: flex; }
  .panel-close { display: inline-flex; }
  .mobile-scrim { display: block; position: fixed; inset: 0; z-index: 65; background: rgba(6,18,14,.35); }
  .chat-head { padding: 10px 13px; }
  .chat-head-actions .badge { display: none; }
  .message-list { padding: 16px 13px 7px; }
  .user-body { max-width: 88%; }
  .composer-zone { padding: 5px 10px 8px; }
  .composer-legal span:nth-child(2) { display: none; }
  .agent-empty { padding: 7px 4px; }
  .agent-empty h2 { font-size: 25px; }
  .prompt-grid { grid-template-columns: 1fr; max-width: 400px; }
  .followups { padding-left: 0; }
}

.conv-title, .advisor-name { font-size: 13px; }
.conv-meta, .storage-note, .storage-sub, .message-meta, .advisor-status { font-size: 11px; color: var(--muted); }
.thinking, .answer-error { font-size: 13px; }
.answer-error { flex-wrap: wrap; padding: 8px; border-radius: 8px; background: #fef4ec; }
.answer-evidence { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.answer-evidence .btn, .followups button { min-height: 36px; }
.followups-label { font-size: 11px; color: var(--muted); }
.message-list { scroll-behavior: auto; }
.go-latest { margin: 0 0 8px auto; display: flex; }
.sample-photo { margin-bottom: 7px; min-height: 34px; }
.composer textarea, .attachment-preview strong { font-size: 14px; }
.attachment-preview small { font-size: 12px; }
.composer-icon, .send-btn { width: 40px; height: 40px; }
.composer-left { min-width: 0; }
.composer-legal { font-size: 11px; color: var(--muted); }
.photo-consent { display: inline-flex; align-items: center; gap: 6px; padding: 4px 0; font-size: 12px; color: var(--muted); cursor: pointer; }
.photo-consent input { flex: 0 0 auto; width: 17px; height: 17px; accent-color: var(--gold); }
@media (max-width: 900px) {
  .composer-legal span:nth-child(2) { display: inline; }
  .composer-mode { display: none; }
}
@media (max-width: 520px) {
  .advisor-status { max-width: 210px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .head-link { display: none; }
  .assistant-avatar { width: 23px; height: 23px; font-size: 7px; }
  .message { gap: 7px; }
  .answer-card { padding: 11px 12px; }
  .composer-hint { display: none; }
}
</style>
