<script setup lang="ts">
import { BookOpen, ChevronRight } from 'lucide-vue-next'
import ProviderUsage from '@/components/ProviderUsage.vue'
import AgentToolTrace from '@/components/AgentToolTrace.vue'
import type { ChatMessage } from '@/types'

defineProps<{ message: ChatMessage }>()
</script>

<template>
  <p v-if="message.composition && message.mode === 'beijing-deepseek'" class="composition">
    DeepSeek 工具计划 · {{ message.composition.path === 'deepseek' ? '已校验在线编排' : message.composition.path === 'local-fallback' ? '正文回退到本地' : '本地正文' }}
    <template v-if="!message.providerCalls?.length && message.composition.elapsed_ms != null"> · 编排 {{ message.composition.elapsed_ms }} ms</template>
    <template v-if="!message.providerCalls?.length && message.composition.tokens"> · 仅编排 {{ message.composition.tokens }} tokens</template>
  </p>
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
