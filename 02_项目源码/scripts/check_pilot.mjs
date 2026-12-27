/** Isolated local acceptance only. Generated pilot responses are never recorded. */
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { readFile } from 'node:fs/promises'
const { chromium } = createRequire(import.meta.url)('playwright')
const base = new URL(process.argv[2] ?? 'http://127.0.0.1:8022')
assert.ok(['127.0.0.1', 'localhost'].includes(base.hostname))
const browser = await chromium.launch({
  channel: process.env.HOUSEMIND_DEMO_CHROME ? undefined : 'chrome',
  executablePath: process.env.HOUSEMIND_DEMO_CHROME || undefined,
})
try {
  const context = await browser.newContext({ reducedMotion: 'reduce', viewport: { width: 1366, height: 768 } })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  const errors = []
  const meta = await (await page.request.get(new URL('/api/meta', base).href)).json()
  assert.equal(meta.mode.vision, 'local')
  assert.equal(meta.mode.llm, 'local')
  page.on('pageerror', e => errors.push(e.message))
  await page.route('**/*', route => new URL(route.request().url()).origin === base.origin ? route.continue() : route.abort())
  const session = await context.newCDPSession(page)
  await session.send('Network.enable')
  await session.send('Network.emulateNetworkConditions', {
    offline: false, latency: 100, downloadThroughput: 375000, uploadThroughput: 125000,
  })
  await page.goto(new URL('/beijing', base).href)
  const card = page.locator('#bj-pilot')
  const button = name => page.getByRole('button', { name, exact: true })
  await button('一键体验望京案例').waitFor()
  const perf = await page.evaluate(() => ({ readyMs: Math.round(performance.now()),
    charts: performance.getEntriesByType('resource').filter(r => /echarts|zrender/i.test(r.name)).length }))
  console.log('Local Chromium, 100 ms latency, 3 Mbps download', perf)
  assert.equal(perf.charts, 0)
  await session.send('Network.emulateNetworkConditions', { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 })
  await card.locator('summary').focus()
  await page.keyboard.press('Enter')
  await button('开始前测').click()
  const answer = async choices => {
    for (const [i, value] of choices.entries()) await card.locator('fieldset').nth(i).getByLabel(value, { exact: true }).check()
  }
  await answer(['是', '否', '是', '不确定'])
  await button('完成前测').click()
  assert.ok(await button('已读，开始后测').isDisabled())
  await button('查看望京报告').click()
  await page.locator('#bj-valuation').waitFor()
  await button('已读，开始后测').click()
  await answer(['否', '是', '否', '是'])
  await button('查看前后变化').click()
  const downloading = page.waitForEvent('download')
  await button('导出匿名记录').click()
  const file = await downloading
  const data = JSON.parse(await readFile(await file.path(), 'utf8'))
  assert.equal(data.schema, 'wangjing-v2')
  assert.equal(data.consent, false)
  assert.ok(file.suggestedFilename().startsWith('private-'))
  assert.ok(['AB', 'BA'].includes(data.order))
  assert.equal(data.before.wrong, data.order === 'AB' ? 3 : 1)
  assert.equal(data.after.correct, data.order === 'AB' ? 2 : 4)
  assert.equal(data.willingness, '未回答')
  await file.delete()
  await card.getByRole('checkbox').check()
  const approved = page.waitForEvent('download')
  await button('导出匿名记录').click()
  const record = await approved
  const volunteered = JSON.parse(await readFile(await record.path(), 'utf8'))
  assert.ok(record.suggestedFilename().startsWith('wangjing-'))
  assert.equal(volunteered.consent, true)
  assert.equal(volunteered.id, data.id)
  await record.delete()
  await button('退出并清空').click()
  await card.locator('summary').click()
  await page.locator('.area-lab .toggle').click()
  await page.locator('.area-lab').getByRole('slider').press('ArrowRight')
  const review = page.locator('details.review')
  await review.locator('summary').click()
  await review.locator('select').first().selectOption({ index: 11 })
  await review.locator('select').last().selectOption({ index: 2 })
  assert.equal(await review.getByText('范围检查已拦截，未调用模型。').count(), 2)
  await review.locator('select').first().selectOption({ index: 0 })
  for (const large of [false, true]) {
    if (large) await button('投屏大字').click()
    for (const width of [320, 390, 768, 1366]) {
      await page.setViewportSize({ width, height: 860 })
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth ? [] :
        [...document.querySelectorAll('body *')].filter(el => el.getBoundingClientRect().right > innerWidth + 1)
          .map(el => [el.className?.toString(), Math.round(el.getBoundingClientRect().right)]).slice(0, 10))
      if (overflow.length) errors.push({ width, large, overflow })
    }
  }
  console.log('Pilot, keyboard, responsive layouts', errors)
  await page.goto(new URL('/knowledge', base).href)
  const question = page.getByLabel('知识库检索问题')
  await question.fill('北京今天签约的合同租金是多少？')
  await button('提问').click()
  await page.getByText(/暂无可用证据/).first().waitFor()
  await question.fill('历史成交估值的参考区间如何校准？')
  await button('提问').click()
  await page.locator('.results-head').getByText(/Chroma 向量|NumPy 向量/).waitFor()
  await page.goto(new URL('/vision', base).href)
  await page.locator('.grant summary').click()
  await button('生成一次性授权码').click()
  await page.locator('.grant code').last().waitFor()
  assert.equal((await page.locator('.grant code').last().innerText()).length, 43)
  // This isolated context just created the bundled demo photo.
  page.once('dialog', dialog => dialog.accept())
  await button('删除服务器照片').click()
  await page.getByText('照片与分析缓存已删除', { exact: false }).waitFor()
  await page.goto(new URL('/market', base).href)
  await page.locator('canvas').first().waitFor()
  assert.deepEqual(errors, [])
  console.log('PASS. Browser simulation only, no user records retained.')
} finally {
  await browser.close()
}
