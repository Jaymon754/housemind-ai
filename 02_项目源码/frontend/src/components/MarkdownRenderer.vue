<script setup lang="ts">
import { computed } from 'vue'
import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'

const props = defineProps<{ content: string; citationIndices?: number[] }>()
const emit = defineEmits<{ cite: [index: number] }>()
const md = new MarkdownIt({ html: false, linkify: true, breaks: true, typographer: true })
md.renderer.rules.text = (tokens, idx) => {
  const text = md.utils.escapeHtml(tokens[idx]?.content ?? '')
  if (!props.citationIndices?.length) return text
  return text.replace(/\[(\d{1,3})\]/g, (marker, digits) => {
    if (!props.citationIndices?.includes(Number(digits))) return marker
    return `<button type="button" class="inline-source" data-source="${digits}" aria-label="查看引用 ${digits}">${marker}</button>`
  })
}
function followCitation(event: MouseEvent) {
  if (!(event.target instanceof HTMLButtonElement)) return
  const index = Number(event.target.dataset.source)
  if (props.citationIndices?.includes(index)) emit('cite', index)
}
const html = computed(() =>
  DOMPurify.sanitize(md.render(props.content), {
    USE_PROFILES: { html: true },
    ADD_ATTR: ['target', 'rel'],
  }),
)
</script>

<template>
  <div class="markdown" @click="followCitation" v-html="html" />
</template>

<style scoped>
.markdown { font-size: 12.5px; line-height: 1.85; color: var(--ink-soft); overflow-wrap: anywhere; }
.markdown :deep(h1), .markdown :deep(h2), .markdown :deep(h3) { font-family: var(--font-serif); font-weight: 650; letter-spacing: -0.02em; color: var(--ink); margin: 1.35em 0 0.5em; line-height: 1.25; }
.markdown :deep(h1) { font-size: 22px; }
.markdown :deep(h2) { font-size: 17px; }
.markdown :deep(h3) { font-size: 14px; }
.markdown :deep(p) { margin: 0.55em 0; }
.markdown :deep(strong) { font-weight: 700; color: var(--ink); }
.markdown :deep(ul), .markdown :deep(ol) { padding-left: 1.3em; margin: 0.6em 0; }
.markdown :deep(li) { margin: 0.3em 0; }
.markdown :deep(blockquote) { margin: 0.9em 0; padding: 8px 13px; border-left: 2px solid var(--gold); background: rgba(29, 90, 150, 0.06); color: var(--muted); }
.markdown :deep(blockquote p) { margin: 0; }
.markdown :deep(code) { background: rgba(15, 23, 42, 0.06); padding: 1px 5px; border-radius: 6px; font-size: 0.88em; }
.markdown :deep(pre) { background: var(--ink); color: var(--paper); padding: 13px; border-radius: 7px; overflow-x: auto; }
.markdown :deep(pre code) { background: none; padding: 0; color: inherit; }
.markdown :deep(a) { color: #82622f; text-decoration: underline; text-underline-offset: 2px; }
.markdown :deep(.inline-source) { display: inline-block; min-width: 27px; min-height: 25px; padding: 1px 5px; margin: 0 2px; background: #e7f1fa; color: #164e78; border: 0; border-radius: 5px; font: 600 12px/1.4 var(--font-sans); cursor: pointer; vertical-align: baseline; }
.markdown :deep(.inline-source:hover), .markdown :deep(.inline-source:focus-visible) { background: #cfe6f7; outline: 2px solid var(--gold); }
.markdown :deep(hr) { border: 0; border-top: 1px solid var(--line); margin: 1.2em 0; }
.markdown :deep(table) { width: 100%; border-collapse: collapse; font-size: 11px; margin: 0.8em 0; }
.markdown :deep(th), .markdown :deep(td) { border-bottom: 1px solid var(--line); padding: 7px 8px; text-align: left; }
</style>
