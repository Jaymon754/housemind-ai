export const questions = [
  { text: '这份估值可以直接当作今天的成交价。', answer: '否', why: '模型只检验过 2025 年 7–8 月的历史成交。' },
  { text: '同一批房源中，实际成交价有可能落在参考区间外。', answer: '是', why: '80% 是目标覆盖率，个别成交可能超出区间。' },
  { text: '用全市挂牌均值换算的月租，就是这套房的合同租金。', answer: '否', why: '换算只提供情景参考，签约金额需要实际合同。' },
  { text: '毛租金收益率还没有扣掉空置和维修成本。', answer: '是', why: '它用月租乘 12 再除以挂牌总价。' },
] as const

export const alternate = [
  { ...questions[0], text: '若要了解当前行情，还需要找更新的成交证据。', answer: '是' },
  { ...questions[1], text: '报告给出参考区间后，这套房的成交价就一定在区间内。', answer: '否' },
  { ...questions[2], text: '只要知道面积和全市每平方米挂牌均租，就能确定租客实际付了多少。' },
  { ...questions[3], text: '估算出租净回报时，需要在毛收益之外考虑维修和空置。' },
] as const

export type Choice = '是' | '否' | '不确定'

export function measure(choices: Choice[], elapsed: number, form: typeof questions | typeof alternate = questions) {
  if (choices.length !== questions.length || !Number.isFinite(elapsed) || elapsed < 0 ||
    !questions.every((_, i) => ['是', '否', '不确定'].includes(choices[i] ?? ''))) {
    throw new Error('请完成全部判断')
  }
  const correct = form.filter((q, i) => choices[i] === q.answer).length
  const unsure = choices.filter(c => c === '不确定').length
  return { choices: [...choices], correct, unsure, wrong: questions.length - correct - unsure, elapsedMs: Math.round(elapsed) }
}
