<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { measure, questions, alternate, type Choice } from '@/lib/pilot'

const props = defineProps<{ ready: boolean; running: boolean }>()
const emit = defineEmits<{ example: [] }>()
const phase = ref<'intro' | 'before' | 'read' | 'after' | 'done'>('intro')
const options: Choice[] = ['是', '否', '不确定']
const choices = ref<Choice[]>([])
const before = ref<ReturnType<typeof measure>>()
const after = ref<ReturnType<typeof measure>>()
const intent = ref('未回答')
const revisit = ref('未回答')
const heading = ref<HTMLElement>()
const order = ref<'AB' | 'BA'>('AB')
const form = computed(() => (phase.value === 'before' ? order.value[0] : order.value[1]) === 'A' ? questions : alternate)
const panel = ref<HTMLDetailsElement>()
const consent = ref(false)
onMounted(() => {
  if (panel.value && new URLSearchParams(location.search).get('pilot') === '1') {
    panel.value.open = true
    panel.value.scrollIntoView({ block: 'start' })
  }
})
const complete = computed(() => questions.every((_, i) => choices.value[i]))
let started = 0
let readMs = 0
let id = ''
let prior = false

async function advance(next: typeof phase.value) {
  phase.value = next
  choices.value = []
  started = performance.now()
  await nextTick()
  heading.value?.focus()
}
function start() {
  order.value = crypto.getRandomValues(new Uint8Array(1))[0]! % 2 ? 'AB' : 'BA'
  prior = props.ready
  id = Array.from(crypto.getRandomValues(new Uint8Array(12)), x => x.toString(16).padStart(2, '0')).join('')
  advance('before')
}
function submit() {
  if (!complete.value) return
  const result = measure(choices.value, performance.now() - started, form.value)
  if (phase.value === 'before') {
    before.value = result
    advance('read')
  } else {
    after.value = result
    advance('done')
  }
}
function proceed() {
  if (!props.ready || props.running) return
  readMs = Math.round(performance.now() - started)
  advance('after')
}
function reset() {
  consent.value = false
  before.value = after.value = undefined
  revisit.value = intent.value = '未回答'
  id = ''
  advance('intro')
}
function download() {
  const data = { schema: 'wangjing-v2', id, prior, order: order.value, consent: consent.value, before: before.value, after: after.value, readMs,
    willingness: intent.value, reuse: revisit.value }
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
  link.download = (consent.value ? 'wangjing-' : 'private-') + id + '.json'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1500)
}
</script>

<template>
  <details ref="panel" id="bj-pilot" class="card pilot">
    <summary>试用反馈 · 看完报告，哪些判断会改变？</summary>
    <div ref="heading" tabindex="-1" class="step" aria-live="polite">
      <template v-if="phase === 'intro'">
        <p>自愿参加。阅读望京案例前后各做 4 道判断题，随机分配两套不同问法，后测结束才显示答案。完成后可选填付费与再用意愿。</p>
        <p>答题与计时仅保留在本页，刷新即可清除。只有主动导出才会生成匿名文件。加载案例会替换当前表单。</p>
        <button type="button" class="btn btn-primary" @click="start">开始前测</button>
      </template>
      <template v-else-if="phase === 'read'">
        <strong>第二步 · 阅读望京 90 ㎡ 两居室报告</strong>
        <p>请查看估值月份、参考区间、租金来源与毛收益率口径，读完后返回这里。</p>
        <button type="button" class="btn btn-primary" :disabled="running" @click="emit('example')">查看望京报告</button>
        <button type="button" class="btn btn-secondary" :disabled="!ready || running" @click="proceed">已读，开始后测</button>
      </template>
      <form v-else-if="phase === 'before' || phase === 'after'" @submit.prevent="submit">
        <strong>{{ phase === 'before' ? '第一步 · 凭当前理解判断' : '第三步 · 阅读后再次判断' }}</strong>
        <fieldset v-for="(q, i) in form" :key="i">
          <legend>{{ i + 1 }}. {{ q.text }}</legend>
          <label v-for="option in options" :key="option">
            <input v-model="choices[i]" type="radio" :value="option" :name="phase + i" /> {{ option }}
          </label>
        </fieldset>
        <button type="submit" class="btn btn-primary" :disabled="!complete">{{ phase === 'before' ? '完成前测' : '查看前后变化' }}</button>
      </form>
      <template v-else-if="before && after">
        <strong>答对 {{ before.correct }} → {{ after.correct }} 题　误判 {{ before.wrong }} → {{ after.wrong }} 题　不确定 {{ before.unsure }} → {{ after.unsure }} 题</strong>
        <p>前测 {{ (before.elapsedMs / 1000).toFixed(1) }} 秒 · 阅读环节含加载 {{ (readMs / 1000).toFixed(1) }} 秒 · 后测 {{ (after.elapsedMs / 1000).toFixed(1) }} 秒。两套题的难度可能有差异，计时只反映本次过程。</p>
        <p>本次顺序 {{ order }}，以下为后测解析。</p>
        <ol><li v-for="q in form" :key="q.text">{{ q.text }} <strong>{{ q.answer }}</strong>。{{ q.why }}</li></ol>
        <label>每份类似核验报告，你愿意支付多少？
          <select v-model="intent" class="select"><option v-for="v in ['未回答','只用免费版','1–5 元','6–15 元','16 元及以上']" :key="v">{{ v }}</option></select>
        </label>
        <label>下次看房还会使用吗？
          <select v-model="revisit" class="select"><option v-for="v in ['未回答','愿意','不确定','不会']" :key="v">{{ v }}</option></select>
        </label>
        <p>导出包含随机编号、题序、是否已载入案例、选项、计时、意愿及授权状态。文件只下载到本机。未勾选时只导出个人副本。</p>
        <label><input v-model="consent" type="checkbox" /> 我自愿把这份记录交给项目组，用于匿名汇总。勾选后仍需自行交付文件。</label>
        <button type="button" class="btn btn-primary" @click="download">导出匿名记录</button>
      </template>
      <button v-if="phase !== 'intro'" type="button" class="btn btn-ghost" @click="reset">退出并清空</button>
    </div>
  </details>
</template>

<style scoped>
.pilot { padding: 15px 18px; line-height: 1.7; color: var(--ink); font-size: 15px; scroll-margin-top: 80px; }
summary { font-weight: 600; cursor: pointer; }
.step { margin-top: 12px; }
.step:focus-visible, summary:focus-visible { outline: 2px solid var(--gold); outline-offset: 4px; }
p, ol { margin: 10px 0; color: var(--ink-soft); }
fieldset { border: none; padding: 0; margin: 14px 0; min-width: 0; }
label { display: inline-flex; gap: 6px; align-items: center; flex-wrap: wrap; margin-right: 20px; min-height: 44px; }
select { max-width: 170px; }
button { margin: 6px 8px 0 0; min-height: 42px; }
</style>
