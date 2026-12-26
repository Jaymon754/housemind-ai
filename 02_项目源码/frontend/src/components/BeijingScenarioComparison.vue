<script setup lang="ts">
import { computed } from 'vue'
import { ArrowLeftRight, Undo2 } from 'lucide-vue-next'
import type { BeijingInputs, BeijingResult } from '@/api/beijing'

const props = defineProps<{
  baseline: BeijingResult
  result: BeijingResult
  floors: string[]
  orientations: string[]
  stale: boolean
  running: boolean
}>()
defineEmits<{ restore: []; clear: [] }>()
const format = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 })
const labels: Record<keyof BeijingInputs, string> = {
  district: '行政区', business: '商圈', community: '小区', area_sqm: '面积', rooms: '室', halls: '厅',
  floor_band: '楼层', orientation: '朝向', month: '月份', asking_price_cny: '挂牌价', monthly_rent_cny: '月租',
}
function describe(key: keyof BeijingInputs, input: BeijingInputs) {
  const value = input[key]
  if (value === null) return key === 'monthly_rent_cny' ? '按面积换算' : '未填'
  if (key === 'floor_band') return props.floors[input.floor_band]
  if (key === 'orientation') return props.orientations[input.orientation]
  if (key === 'asking_price_cny') return format.format(Number(value) / 10000) + ' 万元'
  if (key === 'monthly_rent_cny') return format.format(Number(value)) + ' 元'
  if (key === 'area_sqm') return value + '㎡'
  return String(value)
}
const changes = computed(() => {
  const a = props.baseline.input
  const b = props.result.input
  return (Object.keys(labels) as (keyof BeijingInputs)[])
    .filter((key) => a[key] !== b[key])
    .map((key) => labels[key] + ' ' + describe(key, a) + ' → ' + describe(key, b))
})
const rows = computed(() => {
  const a = props.baseline
  const b = props.result
  const width = (result: BeijingResult) => (result.estimate.high_cny - result.estimate.low_cny) / 10000
  const lines = [
    { name: '点估计', a: a.estimate.value_cny / 10000, b: b.estimate.value_cny / 10000, unit: ' 万' },
    { name: '区间宽度', a: width(a), b: width(b), unit: ' 万' },
    { name: '月租', a: a.rental.scenario_rent_cny_month, b: b.rental.scenario_rent_cny_month, unit: ' 元' },
    { name: '年毛租金', a: a.rental.scenario_rent_cny_month * 12, b: b.rental.scenario_rent_cny_month * 12, unit: ' 元' },
  ]
  if (a.rental.gross_yield_pct !== null && b.rental.gross_yield_pct !== null) {
    lines.push({ name: '毛收益率', a: a.rental.gross_yield_pct, b: b.rental.gross_yield_pct, unit: '%' })
  }
  return lines
})
const delta = (value: number) => (value > 0 ? '+' : '') + format.format(value)
</script>

<template>
  <section class="card scenario" aria-labelledby="scenario-title">
    <header>
      <h2 id="scenario-title"><ArrowLeftRight :size="17" /> 房源情景对照</h2>
      <button type="button" class="btn btn-ghost btn-small" :disabled="running" @click="$emit('clear')">结束对照</button>
    </header>
    <p v-if="stale" role="status">条件已编辑，计算后更新对照。</p>
    <template v-else-if="changes.length">
      <p>{{ changes.join(' · ') }}</p>
      <div class="compare-table" tabindex="0" aria-label="房源对照表，可水平滚动">
        <table>
          <thead><tr><th scope="col">指标</th><th scope="col">原方案</th><th scope="col">当前方案</th><th scope="col">变化</th></tr></thead>
          <tbody>
            <tr v-for="row in rows" :key="row.name">
              <th scope="row">{{ row.name }}</th>
              <td>{{ format.format(row.a) }}{{ row.unit }}</td>
              <td>{{ format.format(row.b) }}{{ row.unit }}</td>
              <td>{{ delta(row.b - row.a) }}{{ row.unit === '%' ? ' 个百分点' : row.unit }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
    <p v-else role="status">已保存原方案。修改房源条件再计算，即可比较估值、区间和租金。</p>
    <button v-if="stale || changes.length" class="btn btn-ghost btn-small restore" type="button" :disabled="running" @click="$emit('restore')">
      <Undo2 :size="14" /> 恢复原方案
    </button>
  </section>
</template>

<style scoped>
.scenario { padding: 16px 18px; display: grid; gap: 10px; min-width: 0; }
header, h2 { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
header { justify-content: space-between; }
h2 { font-size: 16px; }
p { font-size: 13px; line-height: 1.65; color: var(--ink-soft); }
.compare-table { overflow-x: auto; }
table { width: 100%; font-variant-numeric: tabular-nums; border-collapse: collapse; font-size: 13px; }
td, th { text-align: right; padding: 8px 5px; border-bottom: 1px solid var(--line-soft); white-space: nowrap; }
th:first-child { text-align: left; }
thead { color: var(--muted); }
td:last-child { color: var(--gold); font-weight: 700; }
.restore { justify-self: start; }
</style>
