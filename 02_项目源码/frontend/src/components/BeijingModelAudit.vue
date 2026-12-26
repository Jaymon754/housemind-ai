<script setup lang="ts">
import { computed, ref } from 'vue'
import type { BeijingEvaluationSlices } from '@/api/beijing'

const props = defineProps<{ slices: BeijingEvaluationSlices }>()
const tabLabels = {
  district: '行政区',
  predicted_price_band: '预测价段',
  actual_price_band: '实际成交价段',
  community_history: '小区历史样本量',
}
const options = computed(() => (Object.keys(tabLabels) as (keyof BeijingEvaluationSlices)[])
  .filter((key) => props.slices[key] && Object.keys(props.slices[key]).length))
const selected = ref<keyof BeijingEvaluationSlices>('district')
const rows = computed(() => Object.entries(props.slices[selected.value] ?? {})
  .sort((a, b) => a[1].coverage_pct - b[1].coverage_pct))
const format = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 })
function asWan(value: number) {
  return format.format(value / 10_000)
}
</script>

<template>
  <details v-if="options.length" class="card model-audit">
    <summary>查看模型在哪些样本中的误差更大</summary>
    <div class="audit-toolbar">
      <p>2025 年 7–8 月独立测试集。分组覆盖率描述样本上的历史表现，样本少的组波动更大。</p>
      <label class="field">
        <span class="field-label">评测切片</span>
        <select v-model="selected" class="select">
          <option v-for="option in options" :key="option" :value="option">{{ tabLabels[option] }}</option>
        </select>
      </label>
    </div>
    <p v-if="selected === 'actual_price_band'" class="audit-note">实际成交价只在事后评测中可知，房源结果使用预测价段与所属区域的验证记录作提示。</p>
    <div class="audit-table" tabindex="0" aria-label="分组评测表，可水平滚动">
      <table class="data-table">
        <thead><tr><th scope="col">切片</th><th scope="col">样本数</th><th scope="col">平均绝对误差（万元）</th><th scope="col">区间覆盖率</th><th scope="col">区间宽度中位数（万元）</th></tr></thead>
        <tbody>
          <tr v-for="[label, metrics] in rows" :key="label">
            <th scope="row">{{ label }}</th>
            <td>{{ format.format(metrics.rows) }}</td><td>{{ asWan(metrics.mae_cny) }}</td>
            <td>{{ metrics.coverage_pct.toFixed(1) }}%</td><td>{{ asWan(metrics.median_width_cny) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </details>
</template>

<style scoped>
.model-audit { margin: -6px 0 18px; padding: 12px 16px; }
.model-audit summary { font-size: 14px; cursor: pointer; }
.audit-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 10px 18px; flex-wrap: wrap; margin: 12px 0; }
.audit-toolbar p, .audit-note { color: var(--muted); font-size: 13px; line-height: 1.6; }
.audit-toolbar label { flex: 0 0 166px; }
.audit-table { overflow: auto; max-height: 275px; margin-top: 10px; }
.audit-table .data-table { min-width: 480px; }
.audit-table tbody th { padding: 9px; color: var(--ink); font-size: 12px; text-transform: none; }
</style>
