/** Paid acceptance for an isolated local preview. Never accepts a private image path. */
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { createRequire } from 'node:module'
import { mkdir, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
const { chromium } = createRequire(import.meta.url)('playwright')
const [base, dir, optIn] = process.argv.slice(2)
assert.equal(optIn, '--online-with-sample')
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/)
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const report = { calls: [], passed: false }
try {
  await mkdir(dir, { recursive: true })
  const context = await browser.newContext({ viewport: { width: 1480, height: 980 }, deviceScaleFactor: 1.25,
    reducedMotion: 'reduce', locale: 'zh-CN' })
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', error => errors.push(error.name))
  page.setDefaultTimeout(35000)
  await page.route('**/*', async route => {
    const url = new URL(route.request().url())
    if (url.origin !== base) return route.abort()
    if (url.pathname === '/demo/interior.jpg') {
      const response = await route.fetch()
      if (createHash('sha256').update(await response.body()).digest('hex') !==
        '94d87cb43690c0a0e1ccc9f2f569bd2f5b0f50c42f1b1baf34fd1b2f81803c2a') return route.abort()
      return route.fulfill({ response })
    }
    return route.continue()
  })
  const meta = await (await page.request.get(base + '/api/meta')).json()
  assert.equal(meta.mode.vision_model, 'deepseek-flash')
  assert.equal(meta.mode.llm, 'deepseek')
  const btn = name => page.getByRole('button', { name })
  await page.goto(base + '/beijing')
  await btn('一键体验望京案例').click()
  await btn(/带入 AI 顾问/).click()
  await page.getByText('北京房源条件已带入').waitFor()
  await page.getByRole('textbox', { name: '输入问题' }).fill('核对这个北京历史案例的成交、租金和来源，说明区间与可比证据。')
  const stream = page.waitForResponse(r => r.url().endsWith('/api/agent/stream'))
  await page.getByRole('button', { name: '发送', exact: true }).click()
  const response = await stream
  assert.match(response.headers()['content-type'], /text\/event-stream/)
  // The reader cancels the stream immediately after its done event. Verify persisted
  // fields with the same browser session and check the live UI before reloading.
  await page.waitForURL(url => url.searchParams.has('conversation'))
  const conversation = new URL(page.url()).searchParams.get('conversation')
  const history = await (await page.request.get(base + '/api/agent/conversations/' + conversation)).json()
  const saved = history.messages.at(-1)
  report.calls.push(...saved.meta.provider_calls)
  assert.equal(saved.mode, 'beijing-deepseek')
  assert.equal(saved.meta.composition.path, 'deepseek')
  const agent = page.locator('.assistant-message').last()
  const usage = agent.locator('.usage')
  await usage.locator('summary').click()
  await usage.getByText('报告编排', { exact: true }).waitFor()
  await usage.screenshot({ path: join(dir, 'agent-usage.png') })
  const tokens = await usage.locator('summary').innerText()
  await page.reload()
  await usage.locator('summary').waitFor()
  assert.equal(await usage.locator('summary').innerText(), tokens)
  await page.goto(base + '/vision')
  await page.locator('.observation-panel').waitFor()
  const consent = page.getByRole('checkbox', { name: /仅将下一张照片/ })
  assert.equal(await consent.isChecked(), false)
  assert.equal(await page.locator('.usage').count(), 0)
  await consent.check()
  const vision = page.waitForResponse(r => r.url().endsWith('/api/vision/analyze'))
  await btn('使用示例').click()
  const result = await (await vision).json()
  report.calls.push(...result.provider_calls)
  assert.equal(result.mode, 'remote-vision')
  assert.equal(await consent.isChecked(), false)
  await page.locator('.usage summary').click()
  await page.locator('.observation-panel').screenshot({ path: join(dir, 'living-room.png') })
  await page.setViewportSize({ width: 390, height: 860 })
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  page.once('dialog', dialog => dialog.accept())
  await btn('删除服务器照片').click()
  await page.getByText('照片与分析缓存已删除', { exact: false }).waitFor()
  assert.deepEqual(errors, [])
  report.passed = true
} finally {
  await browser.close()
  await writeFile(join(dir, 'browser.json'), JSON.stringify(report, null, 2) + '\n')
  console.log(report.passed, report.calls.map(c => [c.stage, c.total_tokens, c.elapsed_ms]))
}
