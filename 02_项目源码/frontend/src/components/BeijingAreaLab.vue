<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, watch } from 'vue'
import { ChartSpline, ChevronDown, CircleCheck, RotateCcw } from 'lucide-vue-next'
import { beijingApi, type BeijingResult } from '@/api/beijing'
import { areaSweep, type AreaPrice } from '@/lib/beijingArea'

const props = defineProps<{ result: BeijingResult; disabled: boolean }>()
defineEmits<{ apply: [area: number]; compare: [area: number] }>()
const expanded = ref(false)
const busy = ref(false)
const failure = ref('')
const rows = shallowRef<AreaPrice[]>([])
const selected = ref(0)
const base = computed(() => props.result.input.area_sqm)
const original = computed(() => rows.value.findIndex(row => row.area === base.value))
const current = computed(() => rows.value[selected.value])
const delta = computed(() => current.value.value_cny - rows.value[original.value].value_cny)
const wan = (n: number) => (n / 10000).toFixed(2)
const quote = computed(() => props.result.input.asking_price_cny)
const position = computed(() => {
  if (!quote.value) return ''
  return quote.value > current.value.high_cny ? '高于上限' : quote.value < current.value.low_cny ? '低于下限' : '在区间内'
})
let active: AbortController | undefined

function reset() {
  active?.abort()
  active = undefined
  busy.value = false
  expanded.value = false
  failure.value = ''
  rows.value = []
}

watch([() => props.result, () => props.disabled], reset)
onUnmounted(reset)

async function load() {
  if (props.disabled || busy.value) return
  expanded.value = true
  if (rows.value.length) return
  const controller = new AbortController()
  active = controller
  busy.value = true
  failure.value = ''
  try {
    const profile = await beijingApi.areaProfile(props.result.input, controller.signal)
    if (controller.signal.aborted) return
    rows.value = areaSweep(profile, base.value, props.result.estimate)
    selected.value = original.value
  } catch (error) {
    if (!controller.signal.aborted) failure.value = error instanceof Error ? error.message : '推演数据加载失败'
  } finally {
    if (active === controller) busy.value = false
  }
}

// The chart connects discrete, one-square-metre observations. No monotonicity is assumed.
const chart = computed(() => {
  const list = rows.value
  const lo = Math.min(...list.map(r => r.low_cny))
  const hi = Math.max(...list.map(r => r.high_cny))
  const x = (i: number) => 6 + i * 588 / (list.length - 1)
  const y = (n: number) => 131 - 120 * (n - lo) / Math.max(hi - lo, 1)
  const points = (key: keyof AreaPrice) => list.map((r, i) => x(i) + ',' + y(r[key]))
  return {
    x, y, lo, hi, line: points('value_cny').join(' '),
    band: [...points('low_cny'), ...points('high_cny').reverse()].join(' '),
    quoteY: quote.value && quote.value >= lo && quote.value <= hi ? y(quote.value) : null,
  }
})
</script>

<template>
  <section class="card area-lab" aria-label="面积推演">
    <button class="toggle" type="button" :aria-expanded="expanded" aria-controls="area-body"
      :disabled="disabled" @click="expanded ? expanded = false : load()">
      <ChartSpline :size="20" />
      <span><strong>只改面积，估值差多少？</strong><small>浏览器端推演 · 固定位置、户型、楼层和朝向</small></span>
      <span class="action">{{ expanded ? '收起' : '开始推演' }}<ChevronDown :size="16" /></span>
    </button>
    <div v-show="expanded" id="area-body">
      <p v-if="busy" role="status">正在加载当前房源的模型分支，核对初始估值与区间…</p>
      <p v-else-if="failure" role="alert">{{ failure }}。仍可使用完整核验。
        <button type="button" class="btn btn-ghost btn-small" @click="load">重试</button>
      </p>
      <template v-else-if="rows.length">
        <div class="summary" aria-live="polite" aria-atomic="true">
          <div><small>推演面积</small><strong>{{ current.area }} ㎡</strong></div>
          <div><small>历史点估计</small><strong>{{ wan(current.value_cny) }} 万</strong></div>
          <div><small>较 {{ base }} ㎡</small><strong>{{ delta > 0 ? '+' : '' }}{{ wan(delta) }} 万</strong></div>
          <div><small>80% 参考区间</small><strong>{{ wan(current.low_cny) }}–{{ wan(current.high_cny) }} 万</strong></div>
        </div>
        <div class="legend">
          <span>点估计</span><span>参考区间</span>
          <span v-if="quote" :class="{ outside: chart.quoteY === null }">挂牌 {{ wan(quote) }} 万 · {{ position }}</span>
        </div>
        <div class="plot">
          <div class="axis"><span>{{ (chart.hi / 10000).toFixed(1) }} 万</span><span>{{ (chart.lo / 10000).toFixed(1) }} 万</span></div>
          <div class="graph">
            <svg viewBox="0 0 600 142" preserveAspectRatio="none" aria-hidden="true">
              <polygon :points="chart.band" fill="#ddebf9" />
              <line v-if="chart.quoteY !== null" x1="6" x2="594" :y1="chart.quoteY" :y2="chart.quoteY"
                stroke="#a75c11" stroke-dasharray="6 4" stroke-width="2" />
              <polyline :points="chart.line" fill="none" stroke="#1d5a96" stroke-width="3" stroke-linejoin="round" />
              <line :x1="chart.x(selected)" :x2="chart.x(selected)" y1="4" y2="142" stroke="#0f766e" stroke-width="2" />
            </svg>
            <i :style="{ left: chart.x(selected) / 6 + '%', top: chart.y(current.value_cny) / 142 * 100 + '%' }"></i>
          </div>
          <input v-model.number="selected" aria-label="推演建筑面积" :aria-valuetext="current.area + ' 平方米'"
            type="range" min="0" :max="rows.length - 1" step="1" />
          <div class="scale">
            <span>{{ rows[0].area }} ㎡</span><span>每格 1 ㎡</span><span>{{ rows[rows.length - 1].area }} ㎡</span>
          </div>
        </div>
        <footer>
          <button type="button" class="btn btn-ghost btn-small" :disabled="selected === original" @click="selected = original">
            <RotateCcw :size="14" /> 复位
          </button>
          <button type="button" class="btn btn-ghost btn-small" :disabled="selected === original" @click="$emit('compare', current.area)">让 AI 比较两档</button>
          <button type="button" class="btn btn-primary btn-small" :disabled="selected === original" @click="$emit('apply', current.area)">采用 {{ current.area }} ㎡ 并复核</button>
        </footer>
        <p><CircleCheck :size="14" /> 原值与区间已核对。拖动只在本机计算，采用后重新查询归因和可比成交。各点为历史模型情景，差额不能当作每平方米的增值。</p>
      </template>
    </div>
  </section>
</template>

<style scoped>
.area-lab { overflow: hidden; }
.toggle { background: linear-gradient(105deg, #eff6ff, #f5fbfa); width: 100%; border: 0; display: flex; text-align: left; align-items: center; gap: 12px; color: var(--gold); padding: 15px 18px; cursor: pointer; }
.toggle:focus-visible { outline-offset: -3px; }
.toggle:disabled { opacity: .6; cursor: default; }
.toggle strong { font-size: 15px; color: var(--ink); }
.toggle[aria-expanded=true] .action svg { transform: rotate(180deg); }
.action { margin-left: auto; font-size: 13px; font-weight: 700; display: flex; align-items: center; white-space: nowrap; }
small, p, .legend, .plot { font-size: 12px; color: var(--muted); line-height: 1.6; }
small { display: block; }
#area-body { padding: 16px 18px; }
.summary, footer, .legend { display: flex; flex-wrap: wrap; gap: 10px 16px; }
.summary { justify-content: space-between; font-variant-numeric: tabular-nums; }
.summary strong { font-size: clamp(15px, 1.5vw, 19px); }
.summary div:first-child strong { color: var(--positive); }
.legend { margin: 14px 0 2px; }
.legend span::before { display: inline-block; width: 16px; margin-right: 5px; content: ""; vertical-align: middle; border-top: 3px solid var(--gold); }
.legend span:nth-child(2)::before { border-top: 9px solid #ddebf9; }
.legend span:nth-child(3)::before { border-top: 2px dashed #a75c11; }
.legend span.outside::before { display: none; }
.plot { display: grid; grid-template-columns: auto minmax(0, 1fr); column-gap: 7px; font-size: 11px; }
.axis, .scale { display: flex; justify-content: space-between; }
.axis { flex-direction: column; padding: 2px 0; }
.graph { position: relative; height: 142px; background: repeating-linear-gradient(transparent 0 34px, #edf2f8 34px 35px); }
.graph svg { width: 100%; height: 100%; }
.graph i { position: absolute; transform: translate(-50%, -50%); width: 13px; height: 13px; border-radius: 50%; background: var(--positive); border: 2px solid white; }
input, .scale { grid-column: 2; }
input { width: 100%; margin: 0; height: 30px; cursor: pointer; accent-color: var(--positive); }
footer { justify-content: flex-end; margin: 14px 0 10px; gap: 8px; }
p svg { vertical-align: text-bottom; color: var(--positive); }
@media (max-width: 580px) {
  .toggle, #area-body { padding: 12px; }
  .toggle { gap: 5px; }
  .toggle > svg { display: none; }
  .summary > div { flex: 1 0 40%; }
  .summary > div:last-child { flex-basis: 100%; }
  .plot { grid-template-columns: minmax(0, 1fr); }
  .axis { display: none; }
  input, .scale { grid-column: 1; }
  footer { justify-content: start; }
}
</style>
