import assert from 'node:assert/strict'
import { test } from 'node:test'
import { areaSweep, inferArea } from '../src/lib/beijingArea.ts'

const model = {
  base: 100, trees: [[90, -20, [100, 20, 45]], 0.5],
  policy: { method: 'absolute_residual', offsets: [-50, 51] },
}

test('equal thresholds go right and interval ties round to even', () => {
  assert.deepEqual(inferArea(model, 90), { area: 90, value_cny: 120.5, low_cny: 70, high_cny: 172 })
  assert.equal(inferArea(model, 89.99).value_cny, 80.5)
  assert.equal(inferArea(model, 100).value_cny, 145.5)
})

test('price cuts use the upper band and negative absolute bounds are clamped', () => {
  const policy = { method: 'log_residual_by_predicted_price', cuts: [120.5], offsets: [[-1, 1], [0, 0]] }
  assert.equal(inferArea({ ...model, policy }, 90).low_cny, 120)
  assert.equal(inferArea({ ...model, base: 25 }, 89).low_cny, 0)
})

test('sweeps honor both input limits and retain fractional base areas', () => {
  for (const n of [20, 20.01, 70.47, 299.99, 300]) {
    const rows = areaSweep(model, n, inferArea(model, n))
    assert.ok(rows.some(r => r.area === n))
    assert.ok(rows[0].area >= 20 && rows.at(-1).area <= 300)
  }
})

test('mismatched estimates, invalid inputs and corrupt trees never enable a preview', () => {
  assert.throws(() => areaSweep(model, 90, { ...inferArea(model, 90), low_cny: 72 }), /不一致/)
  assert.throws(() => inferArea(model, 301))
  assert.throws(() => inferArea({ ...model, trees: [NaN] }, 90))
})
