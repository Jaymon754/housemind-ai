<script setup lang="ts">
import { computed, reactive, type Component } from 'vue'
import {
  BookOpen,
  Building2,
  Calculator,
  CheckCircle2,
  ChevronDown,
  GitBranch,
  MapPin,
  ScanEye,
  TriangleAlert,
  Wrench,
} from 'lucide-vue-next'
import type { AgentToolCall } from '@/types'

const props = defineProps<{ calls: AgentToolCall[] }>()

const icons: Record<string, Component> = {
  analyze_beijing_sale: Building2,
  compare_beijing_areas: Calculator,
  reference_beijing_rent: Calculator,
  predict_house_price: Building2,
  explain_house_price: GitBranch,
  analyze_market: MapPin,
  calculate_investment: Calculator,
  search_property_knowledge: BookOpen,
  analyze_house_image: ScanEye,
}
const totalLatency = computed(() => props.calls.reduce((sum, call) => sum + (call.latency_ms ?? 0), 0))
const running = computed(() => props.calls.some((call) => call.status === 'running'))
const doneCount = computed(() => props.calls.filter((call) => call.status === 'done').length)
const unfolded = reactive(new Set<string>())

function iconFor(name: string) {
  return icons[name] ?? Wrench
}
function pretty(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}
function argSummary(args: Record<string, unknown>): string {
  return Object.entries(args)
    .slice(0, 4)
    .map(([key, value]) => `${key}=${Array.isArray(value) ? value.join('/') : String(value)}`)
    .join(' · ')
}

function showRaw(id: string, event: Event) {
  const details = event.currentTarget
  if (details instanceof HTMLDetailsElement && details.open) unfolded.add(id)
  else unfolded.delete(id)
}

function asRecord(value: unknown): Record<string, unknown> | undefined {
  if (value && typeof value === 'object' && !Array.isArray(value)) return value as Record<string, unknown>
}

function observations(call: AgentToolCall): string[] {
  const value = asRecord(call.data?.features)?.observations
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string').slice(0, 5) : []
}

function publicSource(call: AgentToolCall): string | undefined {
  const value = call.data?.source_url ?? asRecord(call.data?.source)?.url
  if (typeof value !== 'string') return
  try {
    const url = new URL(value)
    return url.protocol === 'https:' ? url.href : undefined
  } catch {
    return undefined
  }
}
</script>

<template>
  <div class="tool-trace">
    <div class="trace-head">
      <span class="trace-orb" :class="{ active: running }"><Wrench :size="11" /></span>
      <span class="trace-title">工具调用轨迹</span>
      <span class="trace-count">{{ doneCount }}/{{ calls.length }}</span>
      <span v-if="running" class="trace-live"><i />执行中</span>
      <span v-else class="trace-latency">{{ totalLatency }} ms</span>
    </div>
    <div class="trace-list">
      <details v-for="call in calls" :key="call.id" class="trace-item" :class="call.status">
        <summary>
          <span class="tool-icon"><component :is="iconFor(call.name)" :size="14" /></span>
          <span class="tool-copy">
            <span class="tool-name">{{ call.label }}</span>
            <span class="tool-summary">{{ call.status === 'running' ? '正在执行…' : call.summary || call.error || call.reason }}</span>
          </span>
          <span class="tool-state">
            <span v-if="call.status === 'running'" class="spinner" />
            <CheckCircle2 v-else-if="call.status === 'done'" :size="13" class="ok" />
            <TriangleAlert v-else :size="13" class="err" />
            <small v-if="call.latency_ms">{{ call.latency_ms }}ms</small>
            <ChevronDown :size="12" class="chev" />
          </span>
        </summary>
        <div class="trace-detail">
          <div class="detail-block">
            <span class="detail-label">调用原因</span>
            <p>{{ call.reason }}</p>
          </div>
          <div class="detail-block">
            <span class="detail-label">参数</span>
            <code>{{ argSummary(call.arguments ?? {}) || '无附加参数' }}</code>
          </div>
          <div v-if="call.name === 'analyze_house_image' && observations(call).length" class="detail-block">
            <span class="detail-label">照片中的可见线索</span>
            <ul><li v-for="(line, index) in observations(call)" :key="index">{{ line }}</li></ul>
            <p>建议现场核对采光、潮湿迹象和材料状态。照片无法确认结构安全、产权或实际楼龄。</p>
          </div>
          <a v-if="publicSource(call)" :href="publicSource(call)" target="_blank" rel="noopener noreferrer" class="trace-source">查看工具使用的公开来源</a>
          <details class="raw-details" @toggle="showRaw(call.id, $event)">
            <summary>查看原始返回</summary>
            <pre v-if="unfolded.has(call.id)">{{ pretty(call.data ?? call.error ?? {}) }}</pre>
          </details>
        </div>
      </details>
    </div>
  </div>
</template>

<style scoped>
.tool-trace { border: 1px solid var(--line); background: #f8fafc; border-radius: 8px; margin: 11px 0 13px; overflow: hidden; }
.trace-head { display: flex; align-items: center; gap: 7px; padding: 8px 11px; border-bottom: 1px solid var(--line-soft); }
.trace-orb { width: 19px; height: 19px; border-radius: 50%; background: var(--ink); color: var(--gold-light); display: grid; place-items: center; }
.trace-orb.active { animation: pulse-orb 1.6s ease infinite; }
@keyframes pulse-orb { 0%,100% { box-shadow: 0 0 0 0 rgba(29,90,150,.3); } 50% { box-shadow: 0 0 0 5px rgba(29,90,150,0); } }
.trace-title { font-size: 8.5px; font-weight: 650; letter-spacing: .08em; }
.trace-count { font-size: 7.5px; color: var(--muted); border: 1px solid var(--line); border-radius: 99px; padding: 1px 5px; }
.trace-live { margin-left: auto; display: inline-flex; align-items: center; gap: 4px; font-size: 7.5px; color: var(--gold); }
.trace-live i { width: 4px; height: 4px; border-radius: 50%; background: var(--gold); animation: blink 1s infinite; }
@keyframes blink { 50% { opacity: .25; } }
.trace-latency { margin-left: auto; font-size: 7.5px; color: var(--muted-light); }
.trace-list { padding: 3px 7px 6px; }
.trace-item { border-bottom: 1px solid var(--line-soft); }
.trace-item:last-child { border-bottom: 0; }
.trace-item > summary { display: flex; align-items: center; gap: 8px; padding: 7px 4px; cursor: pointer; list-style: none; }
.trace-item > summary::-webkit-details-marker { display: none; }
.tool-icon { width: 23px; height: 23px; border: 1px solid var(--line); border-radius: 7px; display: grid; place-items: center; color: var(--ink-soft); flex: 0 0 auto; background: #ffffff; }
.tool-copy { min-width: 0; flex: 1; display: flex; flex-direction: column; gap: 1px; }
.tool-name { font-size: 8.5px; font-weight: 650; }
.tool-summary { font-size: 7.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 520px; }
.tool-state { display: flex; align-items: center; gap: 5px; flex: 0 0 auto; }
.tool-state small { font-size: 7px; color: var(--muted-light); }
.tool-state .ok { color: var(--positive); }
.tool-state .err { color: var(--negative); }
.chev { color: var(--muted-light); transition: transform .2s; }
.trace-item[open] .chev { transform: rotate(180deg); }
.trace-detail { padding: 0 4px 10px 35px; display: flex; flex-direction: column; gap: 8px; }
.detail-block { display: flex; flex-direction: column; gap: 2px; }
.detail-label { font-size: 6.5px; letter-spacing: .12em; color: var(--muted-light); }
.detail-block p { font-size: 8px; line-height: 1.55; color: var(--muted); }
.detail-block code { font-size: 7.5px; line-height: 1.55; color: var(--ink-soft); word-break: break-all; background: rgba(15,23,42,.04); padding: 4px 6px; border-radius: 6px; }
.raw-details summary { font-size: 7.5px; color: var(--muted); cursor: pointer; }
.raw-details pre { max-height: 190px; overflow: auto; background: var(--ink); color: rgba(248,250,252,.8); padding: 9px; font-size: 7px; line-height: 1.55; border-radius: 7px; margin-top: 5px; }
.trace-title, .tool-name { font-size: 13px; }
.trace-count, .trace-live, .trace-latency, .tool-state small { font-size: 11px; color: var(--muted); }
.trace-item > summary { min-height: 44px; }
.tool-summary { font-size: 12px; white-space: normal; overflow-wrap: anywhere; line-height: 1.5; }
.detail-label { font-size: 11px; color: var(--muted); }
.detail-block p, .detail-block ul, .detail-block code, .raw-details summary, .raw-details pre, .trace-source { font-size: 12px; }
.detail-block ul { padding-left: 16px; margin: 0; color: var(--ink-soft); line-height: 1.65; }
.trace-source { color: var(--gold); text-underline-offset: 3px; text-decoration: underline; }
</style>
