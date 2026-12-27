<script setup lang="ts">
import { computed } from 'vue'
import type { ProviderCall } from '@/types'

const props = defineProps<{ calls?: ProviderCall[] }>()
const stages = { planning: '工具规划', review: '后续决策', audit: '报告复核', composition: '报告编排', rag: '原文核对', vision: '照片理解' }
const details = computed(() => props.calls ?? [])
const tokens = computed(() => details.value.every(call => call.total_tokens != null)
  ? details.value.reduce((sum, c) => sum + (c.total_tokens ?? 0), 0) : null)
const tariff = computed(() => {
  if (!details.value.every(c => c.tariff_cny)) return null
  return [0, 1].map(i => details.value.reduce((sum, c) => sum + (c.tariff_cny?.[i] ?? 0), 0).toFixed(6)).join(' – ')
})
const failure: Record<string, string> = {
  http_401: '请检查服务端密钥', http_402: '请核对模型账户余额', http_429: '请求过于频繁',
  connection: '连接失败', timeout: '请求超时',
}
</script>

<template>
  <details v-if="details.length" class="usage">
    <summary>模型用量 · {{ details.length }} 次请求 · {{ tokens == null ? '用量未完整返回' : tokens.toLocaleString() + ' tokens' }}</summary>
    <div v-for="(call, i) in details" :key="i" class="usage-line">
      <strong>{{ stages[call.stage] }}</strong>
      <span>{{ call.model }} · {{ call.elapsed_ms }} ms</span>
      <span v-if="call.result !== 'received'" class="fail">{{ failure[call.result] ?? '请求未成功' }}</span>
      <span v-else>输入 {{ call.input_tokens ?? '未知' }} · 输出 {{ call.output_tokens ?? '未知' }}</span>
    </div>
    <p v-if="tariff">按<a href="https://api-docs.deepseek.com/zh-cn/quick_start/pricing/" target="_blank" rel="noopener noreferrer">公开费率</a>估算 {{ tariff }} 元（闲时至高峰）。费率取自 2026-12-26，实际费用以账单为准。</p>
    <p v-else>用量来自本次请求记录。缺少计费信息时不估算费用。</p>
  </details>
</template>

<style scoped>
.usage { margin: 10px 0; padding: 10px 14px; border: 1px solid var(--line); background: var(--paper); color: var(--ink-soft); border-radius: 10px; font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; }
summary { cursor: pointer; font-weight: 600; color: var(--ink); }
summary:focus-visible { outline: 2px solid var(--gold); outline-offset: 3px; }
.usage-line { display: flex; gap: 4px 14px; flex-wrap: wrap; margin-top: 8px; font-variant-numeric: tabular-nums; }
p { margin: 8px 0 0; }
a { text-decoration: underline; }
.fail { color: var(--negative); }
</style>
