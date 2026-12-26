<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import type { EChartsOption } from 'echarts'
import type { EChartsType } from 'echarts/core'

const props = withDefaults(
  defineProps<{
    option: EChartsOption
    height?: string
    loading?: boolean
    ariaLabel?: string
  }>(),
  { height: '240px', loading: false, ariaLabel: '数据图表' },
)

const container = ref<HTMLDivElement | null>(null)
const chart = shallowRef<EChartsType | null>(null)
const chartError = ref(false)
const initializing = ref(false)
let observer: ResizeObserver | null = null
let visibilityObserver: IntersectionObserver | null = null
let disposed = false

const render = () => {
  if (!chart.value) return
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  chart.value.setOption(reduceMotion ? { ...props.option, animation: false } : props.option, { notMerge: true, lazyUpdate: true })
}

async function mountChart() {
  if (!container.value || chart.value || disposed || initializing.value) return
  chartError.value = false
  initializing.value = true
  try {
    await import('@/lib/echarts')
    const echarts = await import('echarts/core')
    if (!container.value || disposed || chart.value) return
    chart.value = echarts.init(container.value, undefined, { renderer: 'canvas' })
    render()
    if ('ResizeObserver' in window) {
      observer = new ResizeObserver(() => chart.value?.resize())
      observer.observe(container.value)
    }
  } catch {
    chart.value?.dispose()
    chart.value = null
    chartError.value = true
  } finally {
    initializing.value = false
  }
}

onMounted(() => {
  if (!container.value) return
  if (!('IntersectionObserver' in window)) {
    void mountChart()
    return
  }
  visibilityObserver = new IntersectionObserver(
    (entries) => {
      if (!entries.some((entry) => entry.isIntersecting)) return
      visibilityObserver?.disconnect()
      visibilityObserver = null
      void mountChart()
    },
    { rootMargin: '180px 0px' },
  )
  visibilityObserver.observe(container.value)
})

watch(() => props.option, render, { deep: true })

onBeforeUnmount(() => {
  disposed = true
  visibilityObserver?.disconnect()
  observer?.disconnect()
  chart.value?.dispose()
  chart.value = null
})

</script>

<template>
  <div class="chart-shell" :style="{ height }">
    <div ref="container" class="chart-inner" :aria-label="ariaLabel" role="img" />
    <div v-if="chartError" class="chart-loading chart-error" role="status">
      <p>图表暂时无法加载，页面上的分析结果仍可查看。</p>
      <button type="button" class="btn btn-ghost btn-small" @click="mountChart">重新加载图表</button>
    </div>
    <div v-else-if="loading || !chart" class="chart-loading" role="status" aria-label="加载图表"><span class="spinner" /></div>
  </div>
</template>

<style scoped>
.chart-shell { position: relative; width: 100%; }
.chart-inner { width: 100%; height: 100%; }
.chart-loading { position: absolute; inset: 0; display: grid; place-items: center; background: rgba(255, 255, 255, 0.72); backdrop-filter: blur(2px); }
.chart-error { display: flex; flex-direction: column; justify-content: center; gap: 10px; padding: 12px; text-align: center; color: var(--muted); }
</style>
