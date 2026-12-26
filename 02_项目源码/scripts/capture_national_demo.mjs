/**
 * Capture and verify the real Beijing review workflow in an isolated browser.
 *
 * NODE_PATH=/path/to/node_modules node 02_项目源码/scripts/capture_national_demo.mjs \
 *   http://127.0.0.1:8022 /path/to/frames
 */
import { createRequire } from 'node:module'
import { mkdir } from 'node:fs/promises'
import { join } from 'node:path'

const require = createRequire(import.meta.url)
const { chromium } = require('playwright')
const [base = 'http://127.0.0.1:8022', destination = '.local/frames'] = process.argv.slice(2)
const origin = new URL(base)
if (origin.protocol !== 'http:' || !['localhost', '127.0.0.1', '[::1]'].includes(origin.hostname)) {
  throw new Error('The recording harness runs only on a local review instance.')
}
await mkdir(destination, { recursive: true })
const browser = await chromium.launch({
  channel: process.env.HOUSEMIND_DEMO_CHROME ? undefined : 'chrome',
  executablePath: process.env.HOUSEMIND_DEMO_CHROME || undefined,
  headless: true,
})
try {
  const context = await browser.newContext({
    viewport: { width: 1480, height: 980 },
    deviceScaleFactor: 1.25,
    locale: 'zh-CN',
    reducedMotion: 'reduce',
  })
  await context.route('**/*', (route) =>
    new URL(route.request().url()).origin === origin.origin ? route.continue() : route.abort(),
  )
  const page = await context.newPage()
  page.setDefaultTimeout(20000)
  const errors = []
  page.on('pageerror', (error) => errors.push(error.message))

  const readiness = await context.request.get(new URL('/api/ready', origin).href)
  if (!readiness.ok()) throw new Error('Review instance is not ready: ' + await readiness.text())
  const metadata = await context.request.get(new URL('/api/meta', origin).href)
  if ((await metadata.json()).mode.vision !== 'local' || (await metadata.json()).mode.llm !== 'local') {
    throw new Error('Start the recording instance with empty DEEPSEEK_API_KEY and VISION_API_KEY.')
  }
  await page.goto(origin.href, { waitUntil: 'networkidle' })
  await page.evaluate(() => document.fonts.ready)
  const sample = page.getByRole('button', { name: '一键体验望京案例' })
  await sample.waitFor({ state: 'visible' })
  const shot = async (name, target = null) => {
    const path = join(destination, name + '.png')
    if (target) await target.screenshot({ path, animations: 'disabled' })
    else await page.screenshot({ path, animations: 'disabled' })
    console.log('captured', name)
  }

  await shot('home')
  const audit = page.locator('details.model-audit')
  await audit.locator('summary').click()
  await audit.getByLabel('评测切片').selectOption({ label: '实际成交价段' })
  await audit.getByText(/54\.5%/).waitFor()
  await shot('evaluation', audit)
  await audit.locator('summary').click()
  await sample.click()
  const price = page.locator('#bj-valuation')
  await price.getByText('80% 历史参考区间').waitFor()
  if (!(await price.innerText()).includes('望京')) throw new Error('Wangjing sample did not load.')
  await shot('estimate', price)
  await price.getByText(/商圈级校准/).waitFor()
  const location = page.locator('.location-evidence')
  await location.getByRole('button', { name: '选择小区' }).click()
  if (!await page.locator('#bj-community:focus').count()) throw new Error('Location refinement lost focus.')
  await shot('location', location)
  await location.locator('summary').click()
  await shot('calibration', location)
  await location.locator('summary').click()

  const lab = page.locator('.area-lab')
  const slider = lab.getByRole('slider')
  let requests = 0
  page.on('request', req => { if (req.url().includes('/api/beijing/')) requests++ })
  await lab.locator('.toggle').click()
  await slider.waitFor()
  await shot('area-before', lab)
  const beforeDrag = requests
  for (let n = 0; n < 10; n++) await slider.press('ArrowRight')
  await lab.getByText('100 ㎡', { exact: true }).waitFor()
  await slider.evaluate(node => node.blur())
  await shot('area-after', lab)
  if (requests !== beforeDrag) throw new Error('Local preview issued additional network requests.')
  const preview = await lab.locator('.summary strong').nth(1).innerText()
  await lab.getByRole('button', { name: /采用 100/ }).click()
  await page.locator('.scenario').getByText(/90㎡ → 100㎡/).waitFor()
  const numeric = text => Number.parseFloat(text.replaceAll(',', ''))
  if (Math.abs(numeric(await price.locator('h2').innerText()) - numeric(preview)) > 0.01) {
    throw new Error('Preview and full review differ: ' + preview + ' / ' + await price.innerText())
  }
  await page.getByRole('button', { name: '恢复原方案' }).click()
  await price.getByText('望京演示条件').waitFor()
  await page.getByRole('button', { name: '结束对照' }).click()

  await page.getByRole('button', { name: '价格为什么在这里' }).click()
  const explanation = page.locator('#bj-shap')
  await explanation.getByText('TreeSHAP 价格归因').waitFor()
  await shot('shap', explanation)
  await page.getByRole('button', { name: '核对可比成交' }).click()
  const comparables = page.locator('#bj-comparables')
  await comparables.getByRole('table').waitFor()
  await shot('comparables', comparables)
  await page.getByRole('button', { name: '核对租金与来源' }).click()
  const rental = page.locator('#bj-rental')
  await shot('rent-base', rental)
  await rental.getByRole('button', { name: '试用 8,000 元' }).click()
  await rental.getByText('年毛租金差额').waitFor()
  await shot('rent', rental)
  await rental.getByRole('button', { name: '采用此月租并查看对照' }).click()
  const comparison = page.locator('.scenario')
  await comparison.getByText('1.92%').waitFor()
  await comparison.getByText('+4,405.2 元').waitFor()
  await shot('comparison', comparison)
  await comparison.getByRole('button', { name: '恢复原方案' }).click()
  await price.getByText('望京演示条件').waitFor()
  await shot('restored', comparison)
  await comparison.getByRole('button', { name: '结束对照' }).click()

  await page.getByRole('button', { name: /带入 AI 顾问/ }).click()
  await page.getByText('北京房源条件已带入').waitFor()
  const input = page.getByRole('textbox', { name: '输入问题' })
  const send = page.getByRole('button', { name: '发送', exact: true })
  const assistant = page.locator('.assistant-message').last()
  const ask = async (message, proof) => {
    const count = await page.locator('.assistant-message').count()
    await input.fill(message)
    await send.click()
    await page.locator('.assistant-message').nth(count).waitFor()
    await assistant.getByText(proof, { exact: false }).first().waitFor()
    await send.waitFor({ state: 'visible' })
  }
  await ask('请核对这个北京望京历史案例的成交估值、同月租金和依据来源，说明区间与可比证据。', '知识库查证')
  await assistant.getByRole('button', { name: '查看引用 2', exact: true }).first().click()
  await assistant.locator('a.citation:focus[href*="107471"]').waitFor()
  await shot('source-focus', assistant.locator('.citations'))
  await assistant.getByRole('button', { name: '工具与数据' }).click()
  const trace = assistant.locator('.tool-trace')
  await trace.getByText('工具调用轨迹').waitFor()
  await shot('tools-overview', trace)
  await trace.locator('.trace-item').first().locator('summary').first().click()
  await shot('tools', trace)
  await assistant.getByRole('button', { name: '引用原文' }).click()
  const sources = assistant.locator('.citations')
  if (await sources.locator('a.citation').count() < 2) throw new Error('Source links missing.')
  await shot('sources', sources)

  await ask('把月租调整为 8000 元，只重新核对租金情景。', '它是情景假设')
  const rentTrace = assistant.locator('.tool-trace .tool-name')
  await rentTrace.filter({ hasText: '北京同期挂牌租金' }).waitFor()
  if (await rentTrace.count() !== 1) throw new Error('The rent-only follow-up called additional tools.')
  await shot('agent-rent', assistant.locator('.answer-card'))
  await shot('rent-tool', assistant.locator('.tool-trace'))
  await ask('把面积改为120平，重新估值', '120 ㎡')
  await shot('case-area', page.locator('.composer-zone'))
  await ask('换成海淀区，估值多少？', '已清除原商圈与小区')
  await shot('case-district', page.locator('.composer-zone'))
  await page.reload()
  await page.locator('.active-case').filter({ hasText: /海淀.*120㎡/ }).waitFor()
  await page.getByRole('button', { name: '添加演示照片' }).click()
  await page.getByText('图片已就绪').waitFor()
  const consent = page.getByRole('checkbox', { name: /本地照片分析|仅下一张发往/ })
  if (await consent.isChecked()) throw new Error('Photo upload permission was enabled by default.')
  await shot('photo-consent', page.locator('.composer-zone'))
  await ask('请核对这张照片的可见线索，列出需要现场确认的事项。', '照片现场核验线索')
  await assistant.getByRole('button', { name: '工具与数据' }).click()
  const photo = assistant.locator('.trace-item').first()
  await photo.getByText(/local-vision/).waitFor()
  await photo.locator('summary').first().click()
  await photo.getByText('照片中的可见线索').waitFor()
  await shot('photo', photo)

  await ask('同一套房源，今天市场上大概值多少钱？', '这个请求涉及当前市场')
  const historicalTools = assistant.locator('.tool-trace .tool-name').filter({ hasText: /北京历史成交估值|北京同期挂牌租金/ })
  if (await historicalTools.count()) throw new Error('Out-of-scope request unexpectedly ran a valuation or rent tool.')
  await shot('boundary', assistant.locator('.answer-card'))
  await ask('月租按8500算，收益率呢？', '2.04%')
  await ask('毛租金收益率是否包含维修费？', '维修')
  if (await assistant.locator('.tool-name').count() !== 1) throw new Error('Definition triggered extra tools.')
  await page.goto(new URL('/beijing', origin).href)
  await sample.click()
  await lab.locator('.toggle').click()
  await slider.waitFor()
  for (let n = 0; n < 10; n++) await slider.press('ArrowRight')
  await lab.getByRole('button', { name: '让 AI 比较两档' }).click()
  await page.getByText('北京房源条件已带入').waitFor()
  const comparisonPrompt = await input.inputValue()
  if (!comparisonPrompt.includes('100㎡')) throw new Error('Comparison prompt missing.')
  await page.setViewportSize({ width: 1480, height: 1460 })
  await ask(comparisonPrompt, '对照后保留 90 ㎡ 房源')
  await assistant.getByText('知识库查证').first().waitFor()
  await shot('area-agent', assistant.locator('.answer-card .markdown'))
  await page.reload()
  await page.locator('.active-case').filter({ hasText: /望京.*90㎡/ }).waitFor()
  for (const width of [320, 390, 768]) {
    await page.setViewportSize({ width, height: 860 })
    await page.goto(new URL('/beijing', origin).href)
    await sample.click()
    await price.getByText('望京演示条件').waitFor()
    await lab.locator('.toggle').click()
    await slider.press('ArrowRight')
    await lab.getByText('91 ㎡', { exact: true }).waitFor()
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) {
      throw new Error('Beijing page overflows at ' + width)
    }
  }
  const areaInput = page.locator('input[type=number][min="20"]').first()
  await areaInput.fill('92')
  if (await slider.isVisible() || await lab.locator('.toggle').isEnabled()) throw new Error('Stale area preview.')
  await areaInput.fill('90')
  await page.route('**/api/beijing/area-profile', async route => {
    const response = await route.fetch()
    const profile = await response.json()
    await route.fulfill({ response, json: { ...profile, base: profile.base + 1000 } })
  }, { times: 1 })
  await lab.locator('.toggle').click()
  await lab.getByRole('alert').filter({ hasText: '不一致' }).waitFor()
  if (await slider.isVisible()) throw new Error('Unverified browser inference enabled.')
  await lab.getByRole('button', { name: '重试' }).click()
  await slider.waitFor()
  if (errors.length) throw new Error('Browser page errors: ' + errors.join(' | '))
} finally {
  await browser.close()
}
