<script setup lang="ts">
import { computed } from 'vue'
import { BookOpen, ChevronRight } from 'lucide-vue-next'
import ProviderUsage from '@/components/ProviderUsage.vue'
import AgentToolTrace from '@/components/AgentToolTrace.vue'
import type { ChatMessage } from '@/types'

const { message } = defineProps<{ message: ChatMessage }>()
const ledgerMarks = { covered: '✓', missing: '!', blocked: '—', needs_input: '?' } as const
const ledgerLabels = {
  covered: '用户要求均有证据',
  partial: '仍有缺口',
  blocked: '已停止在数据边界',
  needs_input: '等待补充信息',
} as const
const ledgerLabel = computed(() => message.ledger ? ledgerLabels[message.ledger.verdict] : '')
</script>

<template>
  <p v-if="message.composition && message.mode === 'beijing-deepseek'" class="composition">
    DeepSeek 工具计划 · {{ message.composition.path === 'deepseek' ? '已校验在线编排' : message.composition.path === 'local-fallback' ? '正文回退到本地' : '本地正文' }}
    <template v-if="!message.providerCalls?.length && message.composition.elapsed_ms != null"> · 编排 {{ message.composition.elapsed_ms }} ms</template>
    <template v-if="!message.providerCalls?.length && message.composition.tokens"> · 仅编排 {{ message.composition.tokens }} tokens</template>
  </p>
  <div v-if="message.ledger?.items.length" class="ledger">
    <div class="ledger-head">
      核验清单 <span>{{ message.ledger.covered }} / {{ message.ledger.total }}</span>
      <small>{{ ledgerLabel }}</small>
    </div>
    <div
      v-for="item in message.ledger.items"
      :key="item.id"
      class="ledger-item"
      :class="`ledger-${item.status}`"
    >
      <span class="ledger-mark" aria-hidden="true">{{ ledgerMarks[item.status] }}</span>
      <div class="ledger-copy">
        <strong>{{ item.label }}</strong>
        <small>{{ item.detail }}</small>
      </div>
    </div>
  </div>
  <div v-if="message.audit" class="audit" :class="message.audit.verdict === 'pass' ? 'audit-pass' : 'audit-flag'">
    <div class="audit-head">
      独立模型复核 <small>{{ message.audit.model }}</small>
      <span>{{ message.audit.verdict === 'pass' ? '未发现可定位问题' : `标记 ${message.audit.findings.length} 项` }}</span>
    </div>
    <details v-if="message.audit.findings.length">
      <summary>查看模型意见，需人工核对</summary>
      <div v-for="(finding, index) in message.audit.findings" :key="index" class="audit-finding">
        <p>“{{ finding.span }}”</p>
        <small>{{ finding.kind }} · {{ finding.note }}</small>
      </div>
    </details>
  </div>
  <div v-else-if="message.providerCalls?.some(c => c.stage === 'audit')" class="audit audit-flag">
    未取得有效的跨模型复核结论，请查看下方工具记录。
  </div>
  <div v-else-if="message.mode === 'beijing-deepseek' && message.toolCalls?.some(c => c.name === 'analyze_house_image')" class="audit">
    本轮含照片，已跳过报告的跨模型复核。
  </div>
  <ProviderUsage :calls="message.providerCalls" />
  <div v-if="message.toolCalls?.length" :id="`tools-${message.id}`" class="trace-wrap" tabindex="-1">
    <AgentToolTrace :calls="message.toolCalls" />
  </div>

  <div v-if="message.citations?.length" :id="`citations-${message.id}`" class="citations" tabindex="-1">
    <div class="citations-head"><BookOpen :size="12" /> 引用来源 <span>{{ message.citations.length }}</span></div>
    <a
      v-for="citation in message.citations"
      :key="citation.index"
      :id="`source-${message.id}-${citation.index}`"
      class="citation"
      :href="citation.source_url"
      target="_blank"
      rel="noopener noreferrer"
    >
      <span class="citation-index">{{ citation.index }}</span>
      <span class="citation-copy"><strong>{{ citation.title }}</strong><small>{{ citation.section }} · {{ citation.source_name }}</small></span>
      <ChevronRight :size="12" />
    </a>
  </div>
</template>

<style scoped>
.composition { margin-top: 10px; font-size: 13px; line-height: 1.6; color: var(--muted); }
.ledger { max-width: 720px; margin-top: 10px; border: 1px solid var(--line-soft); border-radius: 8px; padding: 9px 12px; background: #f7fafc; }
.ledger-head { display: flex; align-items: center; gap: 6px; color: var(--muted); font-size: 11px; margin-bottom: 5px; }
.ledger-head span { border: 1px solid var(--line); border-radius: 6px; padding: 0 5px; font-size: 10px; }
.ledger-head small { margin-left: auto; color: var(--muted-light); }
.ledger-item { display: flex; gap: 7px; padding: 5px 0; border-top: 1px solid rgba(15,23,42,.06); }
.ledger-mark { width: 16px; height: 16px; border-radius: 50%; display: grid; place-items: center; flex: 0 0 auto; font-size: 10px; font-weight: 700; }
.ledger-covered .ledger-mark { color: #11655e; background: #dff2ec; }
.ledger-missing .ledger-mark { color: #9a4a13; background: #fbe8d7; }
.ledger-blocked .ledger-mark, .ledger-needs_input .ledger-mark { color: #42566c; background: #e5edf4; }
.ledger-copy { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.ledger-copy strong { font-size: 12px; font-weight: 600; }
.ledger-copy small { font-size: 11px; line-height: 1.5; color: var(--muted); }
.audit { max-width: 720px; margin-top: 8px; border-left: 3px solid var(--line); padding: 5px 10px; font-size: 11px; color: var(--muted); }
.audit-pass { border-color: #15796d; }
.audit-flag { border-color: #b76926; }
.audit-head { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.audit-head small { color: var(--muted-light); }
.audit-head span { margin-left: auto; }
.audit details { margin-top: 4px; }
.audit summary { cursor: pointer; }
.audit-finding { margin-top: 5px; padding-top: 5px; border-top: 1px solid rgba(15,23,42,.06); }
.audit-finding p { margin: 0 0 2px; color: var(--ink); }
.trace-wrap { max-width: 720px; }
.citations { margin-top: 9px; border-top: 1px solid var(--line-soft); padding-top: 8px; }
.citations-head { display: flex; align-items: center; gap: 5px; font-size: 7.5px; letter-spacing: .08em; color: var(--muted); margin-bottom: 4px; }
.citations-head span { border: 1px solid var(--line); padding: 0 4px; border-radius: 6px; font-size: 6.5px; }
.citation { display: flex; align-items: center; gap: 7px; padding: 5px 2px; text-decoration: none; border-bottom: 1px solid rgba(15,23,42,.04); }
.citation:last-child { border-bottom: 0; }
.citation:hover .citation-copy strong { color: var(--gold); }
.citation:focus { background: #e8f2fb; outline: 2px solid var(--gold); border-radius: 5px; }
.citation-index { width: 15px; height: 15px; border: 1px solid var(--line); border-radius: 50%; display: grid; place-items: center; font-size: 6.5px; color: var(--muted); flex: 0 0 auto; }
.citation-copy { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.citation-copy strong { font-size: 8px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.citation-copy small { font-size: 6.5px; color: var(--muted-light); }
.citation > svg { color: var(--muted-light); }
.citations-head, .citation-copy small { font-size: 11px; color: var(--muted); }
.citation-copy strong { font-size: 13px; white-space: normal; overflow-wrap: anywhere; }
.citation-index { width: 21px; height: 21px; font-size: 11px; }
.citation { min-height: 40px; }
.trace-wrap:focus-visible, .citations:focus-visible { outline: 2px solid var(--gold); outline-offset: 3px; border-radius: 7px; }
</style>
