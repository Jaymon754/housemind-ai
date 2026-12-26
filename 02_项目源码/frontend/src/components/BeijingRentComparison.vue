<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowLeftRight } from 'lucide-vue-next'
import type { BeijingResult } from '@/api/beijing'

const props = defineProps<{ result: BeijingResult; stale: boolean }>()
defineEmits<{ apply: [monthlyRent: number] }>()
const alternate = ref<number | ''>('')
const confirmed = ref<number | null>(null)
const format = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 })
const asking = computed(() => props.result.input.asking_price_cny)
const baseline = computed(() => props.result.rental.scenario_rent_cny_month)
const annualDelta = computed(() => confirmed.value === null ? null : (confirmed.value - baseline.value) * 12)
const yieldDelta = computed(() =>
  annualDelta.value !== null && asking.value ? (annualDelta.value / asking.value) * 100 : null,
)
const alternateYield = computed(() =>
  confirmed.value !== null && asking.value ? (confirmed.value * 12 / asking.value) * 100 : null,
)

watch(() => props.result, () => {
  alternate.value = ''
  confirmed.value = null
})

function compare(value = alternate.value) {
  if (props.stale || typeof value !== 'number' || !Number.isFinite(value) || value < 0 || value > 200000) return
  alternate.value = value
  confirmed.value = value
}

function signed(value: number) {
  return (value >= 0 ? '+' : '−') + format.format(Math.abs(value))
}
</script>

<template>
  <section class="rent-comparison" aria-labelledby="bj-rent-comparison">
    <h3 id="bj-rent-comparison"><ArrowLeftRight :size="16" aria-hidden="true" /> 只改月租，比较两种情景</h3>
    <p>房屋条件与历史挂牌价保持固定。情景差额等于每月租金差乘以 12。</p>
    <form class="comparison-input" @submit.prevent="compare()">
      <label class="field">
        <span class="field-label">新月租假设（元/月）</span>
        <input v-model.number="alternate" class="input" type="number" min="0" max="200000" step="1" required :disabled="stale" placeholder="例如 8000" @input="confirmed = null" />
      </label>
      <button class="btn btn-ghost" type="submit" :disabled="stale">比较</button>
      <button class="btn btn-ghost" type="button" :disabled="stale" @click="compare(8000)">试用 8,000 元</button>
    </form>
    <div v-if="confirmed !== null && !stale" class="comparison-results" role="status">
      <div><small>基准月租 · {{ result.rental.scenario_basis === 'user' ? '用户自填' : '挂牌均值换算' }}</small><strong>{{ format.format(baseline) }} 元</strong></div>
      <div><small>新月租 · 用户假设</small><strong>{{ format.format(confirmed) }} 元</strong></div>
      <div v-if="annualDelta !== null"><small>年毛租金差额</small><strong>{{ signed(annualDelta) }} 元</strong></div>
      <div v-if="yieldDelta !== null && alternateYield !== null"><small>新毛租金收益率 · 变化</small><strong>{{ alternateYield.toFixed(2) }}% <span>（{{ signed(yieldDelta) }} 个百分点）</span></strong></div>
    </div>
    <button v-if="confirmed !== null && !stale && confirmed !== baseline" class="btn btn-ghost btn-small apply" type="button" @click="$emit('apply', confirmed)">
      采用此月租并查看对照
    </button>
    <p v-if="!asking">填入历史挂牌价并重新计算，可比较毛租金收益率。</p>
  </section>
</template>

<style scoped>
.rent-comparison { display: grid; gap: 10px; margin-top: 18px; padding-top: 16px; border-top: 1px solid var(--line); }
.rent-comparison h3 { display: flex; align-items: center; gap: 8px; font-size: 15px; }
.rent-comparison p { margin: 0; color: var(--muted); font-size: 13px; line-height: 1.65; }
.comparison-input { display: flex; align-items: end; gap: 8px; flex-wrap: wrap; }
.comparison-input label { flex: 1 1 160px; }
.comparison-input .btn { min-height: 40px; }
.apply { justify-self: start; }
.comparison-results { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.comparison-results div { display: grid; align-content: start; gap: 7px; background: var(--paper-2); border-radius: 7px; padding: 10px; }
.comparison-results small { color: var(--muted); font-size: 12px; }
.comparison-results strong { font-size: 14px; }
.comparison-results strong span { color: var(--muted); font-size: 12px; }
</style>
