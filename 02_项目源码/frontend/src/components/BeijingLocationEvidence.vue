<script setup lang="ts">
import { computed } from 'vue'
import { LocateFixed } from 'lucide-vue-next'
import type { LocationMetrics, LocationScope } from '@/api/beijing'

const props = defineProps<{
  metrics: LocationMetrics
  scope: LocationScope
  hasResult: boolean
  canRefine: boolean
}>()
defineEmits<{ refine: [] }>()
const labels = { district: '行政区', business: '商圈', community: '小区' }
const levels: LocationScope[] = ['district', 'business', 'community']
const maxWidth = computed(() => Math.max(...levels.map((level) => props.metrics[level].median_width_cny), 1))
const current = computed(() => props.metrics[props.scope])
const nextLevel = computed(() => levels[levels.indexOf(props.scope) + 1])
const reduction = computed(() => nextLevel.value
  ? current.value.median_width_cny - props.metrics[nextLevel.value].median_width_cny
  : 0)
const wan = (n: number) => (n / 10000).toFixed(1)
</script>

<template>
  <section class="card location-evidence" aria-labelledby="location-title">
    <header>
      <h2 id="location-title"><LocateFixed :size="17" aria-hidden="true" /> 位置精度与估值误差</h2>
      <span>{{ hasResult ? '本次估值' : '当前选择' }} · {{ labels[scope] }}级</span>
    </header>
    <table>
      <thead>
        <tr><th scope="col">位置</th><th scope="col">区间宽度中位数</th><th scope="col">平均误差¹</th><th scope="col">覆盖率</th></tr>
      </thead>
      <tbody>
        <tr v-for="level in levels" :key="level" :class="{ active: level === scope }" :aria-current="level === scope ? 'true' : undefined">
          <th scope="row">{{ labels[level] }}</th>
          <td><div class="width-cell">
            <span class="track" aria-hidden="true"><i :style="{ width: metrics[level].median_width_cny / maxWidth * 100 + '%' }" /></span>
            {{ wan(metrics[level].median_width_cny) }} 万
          </div></td>
          <td>{{ wan(metrics[level].mae_cny) }} 万</td>
          <td>{{ metrics[level].coverage_pct.toFixed(2) }}%</td>
        </tr>
      </tbody>
    </table>
    <div v-if="nextLevel && canRefine" class="refine">
      <span v-if="reduction > 0">补充{{ labels[nextLevel] }}后，历史测试的区间宽度中位数缩小 <strong>{{ wan(reduction) }} 万元</strong>。</span>
      <button type="button" class="btn btn-ghost btn-small" @click="$emit('refine')">选择{{ labels[nextLevel] }}</button>
    </div>
    <details>
      <summary>¹ 查看误差定义与校准依据</summary>
      <p>对同一批 {{ current.rows.toLocaleString('zh-CN') }} 笔历史成交，依次只保留行政区、保留到商圈、保留原始小区字段。各层分别用 2025 年 5–6 月的残差校准，7–8 月检验。缺少小区历史时使用上一级基准。</p>
      <p>平均误差为估值与成交价之差的绝对值均值。本层同等信息下，可比成交基准的平均误差为 {{ wan(current.comparable_baseline_mae_cny) }} 万元。覆盖率描述整批样本，单套房源的区间宽度以估值结果为准。</p>
      <p v-if="current.uncalibrated_coverage_pct !== undefined">沿用原始小区区间的覆盖率为 {{ current.uncalibrated_coverage_pct }}%，按{{ labels[scope] }}级校准后为 {{ current.coverage_pct }}%。</p>
    </details>
  </section>
</template>

<style scoped>
.location-evidence { padding: 17px 18px; display: grid; gap: 12px; min-width: 0; }
header, .refine { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; }
h2 { display: flex; align-items: center; gap: 7px; font-size: 16px; }
header span { color: var(--gold); font-size: 12px; font-weight: 700; }
table { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
th, td { padding: 9px 6px; border-bottom: 1px solid var(--line-soft); text-align: right; }
thead th { font-weight: 500; font-size: 12px; color: var(--muted); }
th:first-child, th:nth-child(2) { text-align: left; }
.width-cell { display: flex; align-items: center; gap: 12px; }
.track { height: 6px; border-radius: 5px; background: #e4eaf1; flex: 1; }
.track i { display: block; height: 100%; border-radius: inherit; background: #9caebf; }
.active { color: #144d72; background: #ecf5fb; font-weight: 700; }
.active i { background: #28739a; }
.refine { font-size: 13px; line-height: 1.6; }
details { color: var(--muted); font-size: 12px; line-height: 1.7; }
summary { cursor: pointer; }
p { margin-top: 5px; }
@media (max-width: 570px) {
  .location-evidence { padding: 13px 10px; }
  table { font-size: 12px; }
  th, td { padding: 8px 2px; }
  .track { display: none; }
  .width-cell { justify-content: flex-end; }
  th:nth-child(2) { text-align: right; }
}
</style>
