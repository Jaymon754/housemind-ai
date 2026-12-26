import { test } from 'node:test'
import assert from 'node:assert/strict'
import { measure, alternate } from '../src/lib/pilot.ts'

test('pilot snapshots answers and separates uncertainty from incorrect claims', () => {
  const choices = ['否', '不确定', '是', '是']
  const result = measure(choices, 111.8)
  choices[0] = '是'
  assert.deepEqual(result, { choices: ['否', '不确定', '是', '是'], correct: 2, wrong: 1, unsure: 1, elapsedMs: 112 })
})

test('alternate pilot form uses its own key', () => {
  const answers = ['是', '否', '否', '是']
  assert.equal(measure(answers, 0, alternate).correct, 4)
  assert.equal(measure(answers, 0).correct, 2)
})

test('pilot rejects missing, sparse, invalid or negative time measurements', () => {
  for (const values of [[], new Array(4), ['否', '否', '否', '其他']]) assert.throws(() => measure(values, 0))
  assert.throws(() => measure(['是','是','否','否'], -1))
})
