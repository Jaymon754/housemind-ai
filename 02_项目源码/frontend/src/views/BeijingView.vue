<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowRight, Bot, Calculator, Database, ExternalLink, MapPin, TriangleAlert } from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import BeijingReview from '@/components/BeijingReview.vue'
import BeijingPilot from '@/components/BeijingPilot.vue'
import BeijingModelAudit from '@/components/BeijingModelAudit.vue'
import BeijingLocationEvidence from '@/components/BeijingLocationEvidence.vue'
import BeijingRentComparison from '@/components/BeijingRentComparison.vue'
import BeijingScenarioComparison from '@/components/BeijingScenarioComparison.vue'
import BeijingAreaLab from '@/components/BeijingAreaLab.vue'
import { beijingApi, type BeijingInputs, type BeijingMeta, type BeijingResult, type LocationScope } from '@/api/beijing'
import { useAnalysisStore } from '@/stores/analysis'

const largeType = ref(false)
const router = useRouter()
const store = useAnalysisStore()
const meta = ref<BeijingMeta | null>(null)
const result = ref<BeijingResult | null>(store.beijingResult)
const loading = ref(true)
const running = ref(false)
const error = ref('')
const formError = ref('')
const communityError = ref('')
const communities = ref<string[]>([])
const asking = ref<number | ''>('')
const rent = ref<number | ''>('')
const staleInputStatus = '参数已变化。重新计算后可将新结果带入 AI 顾问。'
const example: BeijingInputs = {
  district: '朝阳', business: '望京', community: null, area_sqm: 90, rooms: 2, halls: 1,
  floor_band: 2, orientation: 1, month: '2025-08', asking_price_cny: 5000000, monthly_rent_cny: null,
}
const form = reactive({
  district: '', business: '', community: '', area_sqm: 90, rooms: 2, halls: 1,
  floor_band: 2, orientation: 1, month: '2025-08',
})

const ready = computed(() => meta.value?.available ? meta.value : null)
const businesses = computed(() => ready.value?.businesses[form.district] ?? [])
const scope = computed<LocationScope>(() => {
  const input = result.value?.input ?? form
  return input.community ? 'community' : input.business ? 'business' : 'district'
})
const canRefine = computed(() => scope.value === 'district' ? businesses.value.length > 0 : communities.value.length > 0)
const canRunExample = computed(() => ready.value?.businesses[example.district]?.includes(example.business ?? '')
  && ready.value.months.includes(example.month))
const toInput = (): BeijingInputs => ({
  ...form, business: form.business || null, community: form.community || null,
  halls: form.halls < 0 ? null : form.halls,
  asking_price_cny: asking.value === '' ? null : asking.value * 10000,
  monthly_rent_cny: rent.value === '' ? null : rent.value,
})
const stale = computed(() => {
  const previous = result.value?.input
  const current = toInput()
  return previous !== undefined && (Object.keys(current) as (keyof BeijingInputs)[]).some(
    (key) => current[key] !== previous[key],
  )
})
const shownExample = computed(() => {
  const input = result.value?.input
  return input && (Object.keys(example) as (keyof BeijingInputs)[]).every((key) => input[key] === example[key])
})
const money = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 })
const wan = (value: number) => money.format(value / 10000)
const fmt = (value: number) => money.format(value)
const signedWan = (value: number) => (value >= 0 ? '+' : '−') + wan(Math.abs(value))
const scopeLabel = { community: '小区', business: '商圈', district: '行政区' }
const assessmentLabel = { below: '历史挂牌低于参考区间', within: '历史挂牌落在参考区间内', above: '历史挂牌高于参考区间' }
const maxContribution = computed(() => Math.max(1, ...(result.value?.explanation.contributions ?? []).map(
  (item) => Math.abs(item.amount_cny),
)))

const priceTrack = computed(() => {
  const evidence = result.value
  if (!evidence) return null
  const { low_cny: low, high_cny: high, value_cny: point } = evidence.estimate
  const quote = evidence.input.asking_price_cny
  const left = Math.min(low, quote ?? low)
  const right = Math.max(high, quote ?? high)
  const margin = Math.max((right - left) * 0.06, 1)
  const ratio = (value: number) => (value - left + margin) / (right - left + margin * 2) * 100
  return { start: ratio(low), width: ratio(high) - ratio(low), point: ratio(point), quote: quote === null ? null : ratio(quote) }
})

function applyInput(input: BeijingInputs) {
  const { district, business, community, area_sqm, rooms, halls, floor_band, orientation, month, asking_price_cny, monthly_rent_cny } = input
  Object.assign(form, { district, business: business ?? '', community: community ?? '', area_sqm, rooms, halls: halls ?? -1, floor_band, orientation, month })
  asking.value = asking_price_cny === null ? '' : asking_price_cny / 10000
  rent.value = monthly_rent_cny ?? ''
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const response = await beijingApi.meta()
    meta.value = response
    if (response.available) {
      const previous = store.beijingResult
      if (previous && response.districts.includes(previous.input.district)) applyInput(previous.input)
      else {
        form.district = response.districts.includes('朝阳') ? '朝阳' : response.districts[0] ?? ''
        form.business = response.businesses[form.district]?.includes('望京') ? '望京' : ''
      }
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '北京数据服务加载失败'
  } finally {
    loading.value = false
  }
}

watch(() => [form.district, form.business], async ([district, business], _, onCleanup) => {
  const existing = form.community
  communities.value = []
  communityError.value = ''
  if (!district || !business) return
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  try {
    const response = await beijingApi.communities(district, business, controller.signal)
    if (!controller.signal.aborted) {
      communities.value = response.items
      if (existing && !communities.value.includes(existing)) form.community = ''
    }
  } catch {
    if (!controller.signal.aborted) communityError.value = '小区列表加载失败，仍可按商圈估值。'
  }
})

async function analyze() {
  if (running.value) return
  running.value = true
  formError.value = ''
  try {
    result.value = await beijingApi.analyze(toInput())
    store.beijingResult = result.value
    await nextTick()
    const outcome = document.getElementById('bj-valuation')
    outcome?.focus({ preventScroll: true })
    if (window.matchMedia('(max-width: 850px)').matches) outcome?.scrollIntoView({ block: 'start' })
  } catch (err) {
    formError.value = err instanceof Error ? err.message : '北京历史估值失败'
  } finally {
    running.value = false
  }
}

async function runExample() {
  if (running.value || !canRunExample.value) return
  applyInput(example)
  await analyze()
}

function restoreBaseline() {
  const baseline = store.beijingBaseline
  if (running.value || !baseline) return
  applyInput(baseline.input)
  result.value = baseline
  store.beijingResult = baseline
  formError.value = ''
  goToEvidence('bj-valuation')
}

function applyRent(value: number) {
  if (stale.value || running.value || !result.value) return
  store.beijingBaseline ??= result.value
  rent.value = value
  void analyze()
}

function applyArea(value: number) {
  if (stale.value || running.value || !result.value) return
  store.beijingBaseline ??= result.value
  form.area_sqm = value
  void analyze()
}

function goToEvidence(id: string) {
  const target = document.getElementById(id)
  target?.focus({ preventScroll: true })
  target?.scrollIntoView({ block: 'start' })
}

function openAgent(compareArea: number | null = null) {
  if (!result.value || stale.value || running.value) return
  store.beijing = result.value.input
  store.compareArea = compareArea
  void router.push({ name: 'agent', query: { market: 'beijing' } })
}

onMounted(load)
</script>

<template>
  <div class="page beijing-page" :class="{ projection: largeType }">
    <PageHeader
      eyebrow="BEIJING HOUSING"
      title="北京二手房<em>证据核验</em>"
      lede="首次看房时，先核对价格区间、成交参照和租金假设。估值适用期为 2025 年 7–8 月。"
    >
      <template #actions>
        <button v-if="canRunExample" class="btn btn-primary" type="button" :disabled="running" @click="runExample">
          <Calculator :size="16" /> 一键体验望京案例
        </button>
        <button class="btn btn-ghost" type="button" :aria-pressed="largeType" @click="largeType = !largeType">
          {{ largeType ? '恢复字号' : '投屏大字' }}
        </button>
        <a v-if="meta" class="btn btn-ghost" :href="meta.source.url" target="_blank" rel="noopener noreferrer">
          <Database :size="15" /> 成交数据来源 <ExternalLink :size="12" />
        </a>
      </template>
    </PageHeader>

    <section v-if="loading" class="card beijing-notice" role="status">正在读取北京成交数据…</section>
    <section v-else-if="error || !ready" class="card beijing-notice" role="status">
      <h2 class="card-title">北京模型暂不可用</h2>
      <p>{{ error || (meta && !meta.available ? meta.detail : '找不到模型。') }}</p>
      <button class="btn btn-ghost btn-small" @click="load">重试</button>
    </section>
    <template v-else>
      <section class="beijing-proof" aria-label="历史模型验证">
        <div><span>公开成交快照</span><strong>{{ fmt(ready.metrics.rows_raw) }} 笔</strong><small>{{ ready.source.start }} 至 {{ ready.source.end }}</small></div>
        <div><span>时间留出测试</span><strong>{{ fmt(ready.metrics.test_rows) }} 笔</strong><small>2025 年 7–8 月</small></div>
        <div><span>原始样本平均绝对误差</span><strong>{{ wan(ready.metrics.mae_cny) }} 万元</strong><small>
          {{ ready.metrics.comparable_baseline_mae_cny !== undefined ? '近期可比基准' : '行政区基准' }}
          {{ wan(ready.metrics.comparable_baseline_mae_cny ?? ready.metrics.baseline_mae_cny) }} 万元
        </small></div>
        <div><span>原始样本区间覆盖率</span><strong>{{ ready.metrics.coverage_pct }}%</strong><small>标称覆盖 80%</small></div>
      </section>
      <BeijingPilot v-if="canRunExample" :ready="!!shownExample && !stale" :running="running" @example="runExample" />
      <BeijingReview />
      <BeijingModelAudit v-if="ready.metrics.slices" :slices="ready.metrics.slices" />

      <div class="beijing-layout">
        <form class="card beijing-form" @submit.prevent="analyze">
          <div class="bj-card-title"><MapPin :size="17" /><h2>房源条件</h2></div>
          <p>默认是一组演示条件。两个月共享一个历史成交基准，月份用于匹配租金监测。</p>
          <div class="form-grid bj-fields">
            <label class="field"><span class="field-label">租金参考月份</span><select v-model="form.month" class="select">
              <option v-for="month in ready.months" :key="month" :value="month">{{ month }}</option>
            </select></label>
            <label class="field"><span class="field-label">行政区</span><select v-model="form.district" class="select" required @change="form.business = ''; form.community = ''">
              <option v-for="district in ready.districts" :key="district">{{ district }}</option>
            </select></label>
            <label class="field"><span class="field-label">商圈</span><select id="bj-business" v-model="form.business" class="select" @change="form.community = ''">
              <option value="">全区基准</option><option v-for="business in businesses" :key="business">{{ business }}</option>
            </select></label>
            <label class="field"><span class="field-label">小区</span><select id="bj-community" v-model="form.community" class="select" :disabled="!communities.length">
              <option value="">使用上一级基准</option><option v-for="community in communities" :key="community">{{ community }}</option>
            </select></label>
            <p v-if="communityError" class="form-warning full">{{ communityError }}</p>
            <label class="field full"><span class="field-label">建筑面积（㎡）</span>
              <input v-model.number="form.area_sqm" class="input" type="number" min="20" max="300" step=".01" required />
            </label>
            <label class="field"><span class="field-label">卧室数</span>
              <input v-model.number="form.rooms" class="input" type="number" min="1" max="10" required />
            </label>
            <label class="field"><span class="field-label">厅数</span><select v-model.number="form.halls" class="select">
              <option :value="-1">未知</option><option v-for="halls in 9" :key="halls" :value="halls - 1">{{ halls - 1 }}</option>
            </select></label>
            <label class="field"><span class="field-label">楼层高低</span><select v-model.number="form.floor_band" class="select">
              <option v-for="(floor, index) in ready.floors" :key="floor" :value="index">{{ floor }}</option>
            </select></label>
            <label class="field"><span class="field-label">朝向</span><select v-model.number="form.orientation" class="select">
              <option v-for="(orientation, index) in ready.orientations" :key="orientation" :value="index">{{ orientation }}</option>
            </select></label>
            <label class="field"><span class="field-label">历史挂牌价（万元）</span>
              <input v-model.number="asking" class="input" type="number" min="10" max="5000" step=".01" placeholder="选填" />
            </label>
            <label class="field"><span class="field-label">情景月租（元）</span>
              <input v-model.number="rent" class="input" type="number" min="0" max="200000" step="1" placeholder="选填" />
            </label>
          </div>
          <button class="btn btn-primary btn-block" type="submit" :disabled="running">
            <span v-if="running" class="spinner light" /><Calculator v-else :size="16" />
            {{ running ? '正在计算' : '计算历史估值' }}
          </button>
          <p v-if="formError" class="form-warning" role="alert">{{ formError }}</p>
          <p v-if="stale" class="form-warning" role="status">{{ staleInputStatus }}</p>
        </form>

        <div class="beijing-results">
          <section v-if="!result" class="card beijing-notice" role="status">
            <h2 class="card-title">{{ running ? '正在计算历史参考' : '输入房源条件后查看估值' }}</h2>
            <p>示例房源是望京 90㎡ 两居，历史挂牌价设为 500 万元。可以用它核对模型区间与报价的位置，再调整月租假设。</p>
          </section>
          <section v-else id="bj-valuation" class="beijing-estimate evidence-section" tabindex="-1">
            <div><p>{{ result.input.month }} · {{ [result.input.district, result.input.business, result.input.community].filter(Boolean).join(' · ') }}</p>
              <p v-if="shownExample">望京演示条件</p>
              <h2>{{ wan(result.estimate.value_cny) }} <small>万元</small></h2>
              <span>历史点估计 · {{ fmt(result.estimate.per_sqm_cny) }} 元/㎡</span>
            </div>
            <div class="beijing-range">
              <span>80% 历史参考区间</span>
              <strong>{{ wan(result.estimate.low_cny) }}–{{ wan(result.estimate.high_cny) }} 万元</strong>
              <span v-if="result.reliability?.location_scope">{{ scopeLabel[result.reliability.location_scope] }}级校准 · 留出覆盖 {{ result.estimate.observed_coverage_pct }}%</span>
              <span v-if="result.assessment">{{ assessmentLabel[result.assessment.position] }} · 较点估计 {{ signedWan(result.assessment.difference_cny) }} 万元</span>
            </div>
            <div v-if="priceTrack" class="bj-interval" aria-hidden="true">
              <div class="bj-interval-track">
                <span class="bj-interval-fill" :style="{ left: `${priceTrack.start}%`, width: `${priceTrack.width}%` }" />
                <i class="bj-point" :style="{ left: `${priceTrack.point}%` }" />
                <i v-if="priceTrack.quote !== null" class="bj-quote" :style="{ left: `${priceTrack.quote}%` }" />
              </div>
              <div class="bj-interval-labels"><span>● 历史点估计</span><span v-if="priceTrack.quote !== null">◆ 历史挂牌价</span></div>
            </div>
            <p v-if="stale" class="bj-stale" role="status">{{ staleInputStatus }}</p>
          </section>
          <nav v-if="result" class="bj-evidence-nav" aria-label="本次核验依据">
            <button v-if="!store.beijingBaseline" class="btn btn-ghost btn-small" type="button" :disabled="running || stale" @click="store.beijingBaseline = result">设为对照</button>
            <button class="btn btn-ghost btn-small" type="button" @click="goToEvidence('bj-shap')">价格为什么在这里</button>
            <button class="btn btn-ghost btn-small" type="button" @click="goToEvidence('bj-comparables')">核对可比成交</button>
            <button class="btn btn-ghost btn-small" type="button" @click="goToEvidence('bj-rental')">核对租金与来源</button>
          </nav>
          <BeijingAreaLab v-if="result" :result="result" :disabled="stale || running"
            @apply="applyArea" @compare="openAgent" />
          <BeijingScenarioComparison
            v-if="result && store.beijingBaseline"
            :baseline="store.beijingBaseline" :result="result" :stale="stale" :running="running"
            :floors="ready.floors" :orientations="ready.orientations"
            @restore="restoreBaseline" @clear="store.beijingBaseline = null"
          />
          <BeijingLocationEvidence
            v-if="ready.metrics.by_location" :scope="scope" :metrics="ready.metrics.by_location"
            :has-result="!!result" :can-refine="canRefine && !stale && !running"
            @refine="goToEvidence(scope === 'district' ? 'bj-business' : 'bj-community')"
          />
          <template v-if="result">
          <section v-if="result.reliability?.level === 'caution'" class="card bj-panel bj-caution" aria-label="参考区间适用提醒">
            <div class="bj-card-title"><TriangleAlert :size="16" aria-hidden="true" /><h2>需要更多成交证据</h2></div>
            <ul><li v-for="warning in result.reliability.warnings" :key="warning">{{ warning }}</li></ul>
            <p v-if="result.reliability.district_slice">本区时间留出样本 {{ fmt(result.reliability.district_slice.rows) }} 笔，区间覆盖 {{ result.reliability.district_slice.coverage_pct.toFixed(1) }}%。</p>
            <p v-if="result.reliability.predicted_price_slice">同预测价段{{ result.reliability.predicted_price_band ? `（${result.reliability.predicted_price_band}）` : '' }}留出样本 {{ fmt(result.reliability.predicted_price_slice.rows) }} 笔，区间覆盖 {{ result.reliability.predicted_price_slice.coverage_pct.toFixed(1) }}%。</p>
          </section>
          <section id="bj-shap" class="card bj-panel evidence-section" tabindex="-1">
            <div class="bj-card-title"><h2>TreeSHAP 价格归因</h2></div>
            <p>从基准值 {{ wan(result.explanation.base_cny) }} 万元出发，各项贡献相加得到历史点估计（显示值已四舍五入）。</p>
            <ul class="bj-contributions">
              <li v-for="item in result.explanation.contributions" :key="item.feature">
                <span>{{ item.label }}</span>
                <span class="contribution-track" aria-hidden="true"><i :class="{ negative: item.amount_cny < 0 }" :style="{ width: `${Math.abs(item.amount_cny) / maxContribution * 100}%` }" /></span>
                <strong>{{ signedWan(item.amount_cny) }} 万元</strong>
              </li>
            </ul>
          </section>
          <section id="bj-comparables" class="card bj-panel evidence-section" tabindex="-1">
            <div class="bj-card-title"><h2>可比成交组</h2></div>
            <p>{{ result.comparables_period.start }} 至 {{ result.comparables_period.end }} · 同卧室数、同面积段 · 每组至少 5 笔。</p>
            <div v-if="result.comparables.length" class="beijing-table">
              <table class="data-table">
                <thead><tr><th scope="col">匹配范围</th><th scope="col">笔数</th><th scope="col">成交中位数</th><th scope="col">单价中位数</th></tr></thead>
                <tbody><tr v-for="group in result.comparables" :key="group.scope">
                  <td>{{ group.community ?? group.business ?? group.district }}<small>{{ scopeLabel[group.scope] }} · {{ group.rooms }} 室，{{ group.area_min }}–{{ group.area_max }}㎡</small></td>
                  <td>{{ fmt(group.count) }}</td><td>{{ wan(group.median_price_cny) }} 万</td><td>{{ fmt(group.median_unit_cny) }} 元/㎡</td>
                </tr></tbody>
              </table>
            </div>
            <p v-else>同户型、同面积段的样本不足，暂无可比组。</p>
            <div class="bj-source-links"><a :href="result.source.url" target="_blank" rel="noopener noreferrer">公开成交快照 <ExternalLink :size="12" /></a></div>
          </section>
          <section id="bj-rental" class="card bj-panel evidence-section" tabindex="-1">
            <div class="bj-card-title"><h2>同期租赁参考</h2></div>
            <p>{{ result.rental.period }} · {{ result.rental.scope }} {{ result.rental.unit_cny_sqm_month.toFixed(2) }} 元/㎡·月。
              按建筑面积换算约 <strong>{{ fmt(result.rental.area_scaled_cny_month) }} 元/月</strong>，仅用于情景计算。</p>
            <p v-if="result.rental.gross_yield_pct !== null">
              毛租金收益率 <strong>{{ result.rental.gross_yield_pct.toFixed(2) }}%</strong>。
              使用{{ result.rental.scenario_basis === 'user' ? '自填月租' : '全市挂牌样本换算月租' }}
              {{ fmt(result.rental.scenario_rent_cny_month) }} 元与自填挂牌价计算，未扣除空置、费用和税费。
            </p>
            <div class="bj-source-links">
              <a :href="result.rental.source_url" target="_blank" rel="noopener noreferrer">同期月报 <ExternalLink :size="12" /></a>
              <a :href="result.rental.method_url" target="_blank" rel="noopener noreferrer">挂牌抽样口径 <ExternalLink :size="12" /></a>
              <a :href="result.rental.official_reference_url" target="_blank" rel="noopener noreferrer">住建委整租资料 <ExternalLink :size="12" /></a>
            </div>
            <BeijingRentComparison :result="result" :stale="stale || running" @apply="applyRent" />
          </section>
          <button class="btn btn-primary bj-agent" :disabled="stale || running" @click="openAgent()">
            <Bot :size="17" /> 带入 AI 顾问核对证据 <ArrowRight :size="15" />
          </button>
          </template>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.beijing-layout { display: grid; grid-template-columns: minmax(260px, 340px) minmax(0, 1fr); gap: 18px; align-items: start; }
.beijing-proof { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 1px; border: 1px solid var(--line); background: var(--line); border-radius: 10px; overflow: hidden; margin-bottom: 18px; }
.beijing-proof div { display: grid; gap: 5px; padding: 14px; background: white; }
.beijing-proof span, .beijing-proof small { font-size: 11px; color: var(--muted); }
.beijing-proof strong { font-size: clamp(15px, 1.8vw, 22px); }
.beijing-form, .bj-panel, .beijing-notice { padding: 18px; }
.bj-card-title { display: flex; align-items: center; gap: 8px; }
.bj-card-title h2 { font-size: 16px; }
.beijing-form p, .bj-panel p, .beijing-notice p { font-size: 12px; line-height: 1.65; color: var(--muted); margin: 8px 0; }
.beijing-form .form-warning { color: var(--negative); }
.bj-fields { margin: 16px 0; }
.beijing-results { display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; min-width: 0; }
.beijing-estimate { display: grid; grid-template-columns: 1fr 1fr; align-items: end; gap: 14px; padding: 22px; border-radius: 10px; background: var(--ink-deep); color: #fff; }
.beijing-estimate h2 { font-size: clamp(28px, 3.4vw, 46px); }
.beijing-estimate h2 small { font-size: 14px; }
.beijing-estimate span, .beijing-estimate p { font-size: 13px; color: #cbd5e1; }
.beijing-range { display: grid; gap: 5px; }
.beijing-range strong { font-size: clamp(14px, 1.65vw, 19px); }
.bj-interval { grid-column: 1 / -1; }
.bj-interval-track { position: relative; height: 8px; border-radius: 999px; background: #344960; margin: 8px 0; }
.bj-interval-fill { position: absolute; inset-block: 0; border-radius: 999px; background: #74b8c9; }
.bj-point, .bj-quote { position: absolute; top: 50%; width: 11px; height: 11px; background: #fff; transform: translate(-50%, -50%); }
.bj-point { border-radius: 50%; }
.bj-quote { background: #fac67d; transform: translate(-50%, -50%) rotate(45deg); }
.bj-interval-labels { display: flex; flex-wrap: wrap; gap: 8px 16px; }
.bj-interval-labels span:first-child { color: #fff; }
.bj-interval-labels span:nth-child(2) { color: #fac67d; }
.beijing-estimate .bj-stale { grid-column: 1 / -1; color: #ffe0a8; }
.bj-caution { background: #fff8eb; border-color: #e4c585; }
.bj-caution ul { margin: 10px 0; padding-left: 20px; line-height: 1.6; }
.bj-evidence-nav { display: flex; flex-wrap: wrap; gap: 8px; }
.bj-evidence-nav .btn { min-height: 38px; }
.evidence-section, .bj-fields select { scroll-margin-top: 80px; }
.evidence-section:focus-visible { outline: 2px solid var(--gold); outline-offset: 3px; }
.bj-contributions { list-style: none; padding: 0; margin: 12px 0 0; }
.bj-contributions li { display: grid; grid-template-columns: minmax(80px, 1.45fr) minmax(15px, 1fr) minmax(72px, .85fr); gap: 8px; align-items: center; font-size: 13px; padding: 7px 0; border-bottom: 1px solid var(--line-soft); }
.bj-contributions strong { text-align: right; }
.contribution-track { height: 6px; background: #edf2f7; border-radius: 8px; overflow: hidden; }
.contribution-track i { display: block; height: 100%; background: var(--gold); }
.contribution-track .negative { background: var(--clay); }
.beijing-table { overflow-x: auto; }
.beijing-table td small { display: block; color: var(--muted); margin-top: 4px; }
.bj-source-links { display: flex; flex-wrap: wrap; gap: 8px 14px; font-size: 12px; margin-top: 12px; }
.bj-source-links a { display: inline-flex; align-items: center; gap: 4px; color: var(--gold); text-decoration: underline; }
.bj-agent { justify-self: start; }
@media (max-width: 850px) { .beijing-layout { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 530px) {
  .beijing-proof, .bj-fields { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .beijing-estimate { grid-template-columns: 1fr; }
  .beijing-table .data-table { min-width: 340px; }
}
@media (max-width: 360px) {
  .beijing-page :deep(.page-actions) { flex-direction: column; align-items: stretch; }
}
.beijing-page :deep(.page-actions) { flex-wrap: wrap; }
@media (max-width: 660px) {
  .beijing-page :deep(.page-actions .btn) { flex: 1 1 130px; white-space: normal; min-height: 42px; height: auto; }
}
.projection :deep(:is(p, small, td, th, label, .field-label, .btn, select, input, summary, li, legend, .beijing-proof span)) {
  font-size: 16px; line-height: 1.65; overflow-wrap: anywhere;
}
.projection :deep(:is(select, input:not([type="range"]):not([type="radio"]), .btn)) { min-height: 44px; height: auto; }
.projection :deep(.btn) { white-space: normal; }
.projection :deep(:focus-visible) { outline: 3px solid var(--gold); outline-offset: 3px; }
@media (max-width: 1100px) { .projection .beijing-proof { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 480px) { .projection .beijing-proof { grid-template-columns: minmax(0, 1fr); } }
</style>
