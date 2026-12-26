import { request } from './client'
import type { AreaProfile } from '@/lib/beijingArea'

export interface BeijingInputs {
  district: string
  business: string | null
  community: string | null
  area_sqm: number
  rooms: number
  halls: number | null
  floor_band: number
  orientation: number
  month: string
  asking_price_cny: number | null
  monthly_rent_cny: number | null
}

interface BeijingSource {
  label: string
  url: string
  start: string
  end: string
  sha256: string
}

export interface BeijingEvaluationSlice {
  rows: number
  mae_cny: number
  coverage_pct: number
  median_width_cny: number
}

export type LocationScope = 'district' | 'business' | 'community'
export type LocationMetrics = Record<LocationScope, BeijingEvaluationSlice & {
  comparable_baseline_mae_cny: number
  uncalibrated_coverage_pct?: number
  slices?: BeijingEvaluationSlices
}>

export type BeijingEvaluationSlices = Partial<Record<
  'district' | 'actual_price_band' | 'predicted_price_band' | 'community_history',
  Record<string, BeijingEvaluationSlice>
>>

export type BeijingMeta = { available: false; source: BeijingSource; detail: string } | {
  available: true
  source: BeijingSource
  districts: string[]
  businesses: Record<string, string[]>
  floors: string[]
  orientations: string[]
  months: string[]
  metrics: {
    rows_raw: number
    rows_clean: number
    test_rows: number
    mae_cny: number
    baseline_mae_cny: number
    comparable_baseline_mae_cny?: number
    coverage_pct: number
    r2: number
    slices?: BeijingEvaluationSlices
    by_location?: LocationMetrics
  }
}

export interface BeijingResult {
  source: BeijingSource
  input: BeijingInputs
  estimate: {
    value_cny: number
    low_cny: number
    high_cny: number
    per_sqm_cny: number
    nominal_pct: number
    observed_coverage_pct: number
  }
  assessment: { position: 'below' | 'within' | 'above'; difference_cny: number } | null
  explanation: {
    base_cny: number
    contributions: { feature: string; label: string; value: number | string | null; amount_cny: number }[]
  }
  comparables: {
    scope: 'district' | 'business' | 'community'
    district: string
    business?: string
    community?: string
    rooms: number
    area_min: number
    area_max: number
    count: number
    median_price_cny: number
    median_unit_cny: number
  }[]
  comparables_period: { start: string; end: string }
  reliability?: {
    method: string
    location_scope?: LocationScope | null
    level: 'standard' | 'caution'
    warnings: string[]
    district_slice: BeijingEvaluationSlice | null
    predicted_price_slice: BeijingEvaluationSlice | null
    predicted_price_band?: string
    community_history_rows: number | null
    community_history_slice?: BeijingEvaluationSlice | null
  }
  rental: {
    period: string
    scope: string
    unit_cny_sqm_month: number
    area_scaled_cny_month: number
    source_url: string
    method_url: string
    official_reference_url: string
    scenario_rent_cny_month: number
    scenario_basis: 'user' | 'city_sample'
    gross_yield_pct: number | null
  }
}

export const beijingApi = {
  meta: () => request<BeijingMeta>('/api/beijing/meta'),
  communities: (district: string, business: string, signal: AbortSignal) =>
    request<{ items: string[] }>(
      `/api/beijing/communities?${new URLSearchParams({ district, business })}`, { signal },
    ),
  analyze: (input: BeijingInputs) =>
    request<BeijingResult>('/api/beijing/analyze', { method: 'POST', body: JSON.stringify(input) }),
  areaProfile: (input: BeijingInputs, signal: AbortSignal) =>
    request<AreaProfile>('/api/beijing/area-profile', {
      method: 'POST', signal,
      body: JSON.stringify({ ...input, asking_price_cny: null, monthly_rent_cny: null }),
    }),
}
