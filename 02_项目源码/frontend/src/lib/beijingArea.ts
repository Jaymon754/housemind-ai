/** The server fixes seven features. Each remaining fork tests area < threshold. */
export type AreaBranch = number | [number, AreaBranch, AreaBranch]
type Pair = [number, number]
export interface AreaProfile {
  base: number
  trees: AreaBranch[]
  policy: { method: 'absolute_residual'; offsets: Pair }
    | { method: 'log_residual_by_predicted_price'; cuts: number[]; offsets: Pair[] }
}
export interface AreaPrice {
  area: number
  value_cny: number
  low_cny: number
  high_cny: number
}

// Match Python round at a half-yuan boundary.
function nearestEven(n: number) {
  const floor = Math.floor(n)
  return n - floor === 0.5 ? floor + floor % 2 : Math.round(n)
}

export function inferArea(profile: AreaProfile, area: number): AreaPrice {
  if (!Number.isFinite(area) || area < 20 || area > 300 || !profile.trees.length) {
    throw new Error('面积或模型分支无效')
  }
  const input = Math.fround(area)
  let point = Math.fround(profile.base)
  // XGBoost accumulates ordered leaf values in float32, including the intercept.
  for (let node of profile.trees) {
    while (Array.isArray(node)) node = input < Math.fround(node[0]) ? node[1] : node[2]
    point = Math.fround(point + Math.fround(node))
  }
  const policy = profile.policy
  let low: number, high: number
  if (policy.method === 'absolute_residual') {
    low = point + policy.offsets[0]
    high = point + policy.offsets[1]
  } else if (policy.method === 'log_residual_by_predicted_price') {
    const band = policy.cuts.filter(cut => point >= cut).length
    const [a, b] = policy.offsets[band]
    low = point * Math.exp(a)
    high = point * Math.exp(b)
  } else {
    throw new Error('未知校准方法')
  }
  if (![point, low, high].every(Number.isFinite) || point <= 0 || low > point || high < point) {
    throw new Error('该范围存在异常模型输出')
  }
  return { area, value_cny: point, low_cny: nearestEven(Math.max(0, low)), high_cny: nearestEven(high) }
}

export function areaSweep(profile: AreaProfile, area: number, estimate: Omit<AreaPrice, 'area'>) {
  const current = inferArea(profile, area)
  if (Math.abs(estimate.value_cny - current.value_cny) > 0.01 ||
    estimate.low_cny !== current.low_cny || estimate.high_cny !== current.high_cny) {
    throw new Error('本地结果与服务器不一致，请重新核验房源')
  }
  const rows: AreaPrice[] = []
  for (let offset = -30; offset <= 30; offset++) {
    const next = Number((area + offset).toFixed(2))
    if (next >= 20 && next <= 300) rows.push(inferArea(profile, next))
  }
  return rows
}
