<script setup lang="ts">
import { onUnmounted, ref } from 'vue'
import { request } from '@/api/client'

const props = defineProps<{ imageId: string }>()
const code = ref('')
const pending = ref(false)
const error = ref(false)
let timer: number | undefined
let closed = false
onUnmounted(() => { closed = true; window.clearTimeout(timer) })
async function issue() {
  pending.value = true
  error.value = false
  code.value = ''
  window.clearTimeout(timer)
  try {
    const response = await request<{ authorization_code: string; expires_in: number }>('/api/vision/mcp-grant', {
      method: 'POST', body: JSON.stringify({ image_id: props.imageId }),
    })
    if (closed) return
    code.value = response.authorization_code
    timer = window.setTimeout(() => { code.value = '' }, response.expires_in * 1000)
  } catch { error.value = true }
  finally { pending.value = false }
}
</script>

<template>
  <details class="card grant">
    <summary>授权 MCP 客户端读取本次观察</summary>
    <p>仅分享本次分析结果。授权码 5 分钟内有效，用一次即失效。重新生成会替换旧码。仅在可信客户端的工具参数中填写，避免发到对话或网址里。</p>
    <button class="btn btn-secondary btn-small" :disabled="pending" @click="issue">{{ code ? '重新生成' : '生成一次性授权码' }}</button>
    <div aria-live="polite">
      <p v-if="error">授权未完成，请确认已分析图片后重试。</p>
      <template v-if="code">
        <p>image_id <code>{{ imageId }}</code></p>
        <p>authorization_code <code>{{ code }}</code></p>
      </template>
    </div>
  </details>
</template>

<style scoped>
.grant { padding: 16px; font-size: 14px; line-height: 1.7; min-width: 0; }
summary { cursor: pointer; font-weight: 600; }
p { margin: 8px 0; }
code { display: block; overflow-wrap: anywhere; user-select: all; }
</style>
