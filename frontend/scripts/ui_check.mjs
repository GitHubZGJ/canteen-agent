// M2 UI 验证：playwright-core + 本机 Edge 无头。
// 覆盖：路由守卫、错误登录提示、正确登录、KPI 与 API 一致、图表渲染、
// 菜品分析四标签页、单品抽屉；fullPage 截图供人工复核。
import { chromium } from 'playwright-core'
import { checkStreamStates } from './check_agent_stream.mjs'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const shotDir = process.env.UI_SCREENSHOT_DIR || path.resolve(__dirname, '../../.run/ui')
fs.mkdirSync(shotDir, { recursive: true })

const edgeCandidates = [
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
]
const executablePath = edgeCandidates.find((p) => fs.existsSync(p))
if (!executablePath) {
  console.error('[FAIL] 未找到本机 Edge')
  process.exit(1)
}

const results = []
function check(name, cond, detail = '') {
  results.push(cond)
  console.log(`[${cond ? 'PASS' : 'FAIL'}] ${name}${detail ? `（${detail}）` : ''}`)
}

const base = process.env.UI_BASE_URL || 'http://127.0.0.1:5173'
const browser = await chromium.launch({ executablePath, headless: true })
try {
  const desktop = { width: 1440, height: 900 }
  const mobile = { width: 390, height: 844 }
  const browserContext = await browser.newContext({ viewport: desktop, reducedMotion: 'reduce' })
  const page = await browserContext.newPage()
  const fits = () => page.evaluate(() => {
    const root = document.querySelector('.el-main')
    return document.body.scrollWidth <= innerWidth + 1 && (!root || root.scrollWidth <= root.clientWidth + 1)
  })
  const screenshot = async name => {
    await page.locator('.el-main').evaluate(el => { el.scrollTop = 0 })
    await page.waitForFunction(() => Array.from(document.querySelectorAll('[data-chart-ready]'))
      .every(chart => !chart.clientWidth || chart.dataset.chartReady === 'true'))
    await page.locator('.el-message').first().waitFor({ state: 'hidden', timeout: 10000 })
    await page.screenshot({ path: path.join(shotDir, name), fullPage: true, animations: 'disabled' })
  }

  const pageErrors = []
  page.on('pageerror', error => pageErrors.push(error.message))
  let dashboardRequests = 0
  page.on('request', request => {
    if (new URL(request.url()).pathname === '/api/dashboard/summary') dashboardRequests++
  })
  const mobileCheck = async (name, filename) => {
    await page.setViewportSize(mobile)
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    await screenshot(filename + '_mobile.png')
    check('手机页面宽度正常 · ' + name, await fits())
    await page.setViewportSize(desktop)
  }

  // 1. 未登录访问受保护路由 → 跳登录页
  await page.goto(`${base}/dashboard`)
  await page.waitForURL('**/login', { timeout: 10000 })
  check('路由守卫拦截未登录', page.url().endsWith('/login'))

  await page.evaluate(() => {
    localStorage.setItem('token', 'incomplete')
    localStorage.setItem('user', '{')
  })
  await page.goto(`${base}/dashboard`)
  await page.waitForURL('**/login', { timeout: 10000 })
  check('损坏的登录缓存自动清理并返回登录页',
    await page.evaluate(() => !localStorage.getItem('token') && !localStorage.getItem('user')))
  check('未认证时不发起经营数据请求', dashboardRequests === 0)

  // 2. 错误密码 → 明确错误提示
  await page.fill('input[placeholder="请输入账号"]', 'admin')
  await page.fill('input[type="password"]', 'wrong-pass')
  await page.click('button:has-text("登录")')
  await page.waitForSelector('.el-message--error', { timeout: 10000 })
  const errText = await page.locator('.el-message--error').textContent()
  check('错误登录提示明确', errText.includes('用户名或密码错误'), errText.trim())

  // 3. 正确登录 → 经营大屏
  await page.fill('input[type="password"]', 'Admin@123')
  await page.click('button:has-text("登录")')
  await page.waitForURL('**/dashboard', { timeout: 10000 })
  await page.waitForFunction(
    () => document.querySelector('[data-testid="kpi-value"]')?.textContent?.includes('¥'), undefined, { timeout: 20000 })
  await page.waitForFunction(() => document.querySelectorAll('canvas').length >= 4, undefined, { timeout: 20000 })
  check('大屏四张图表渲染', true)
  check('首次导航只请求一次看板汇总', dashboardRequests === 1, '实际 ' + dashboardRequests + ' 次')

  // 4. KPI 数字与 API 一致
  const webHeaders = { 'X-Canteen-Client': 'web', Origin: base }
  const identity = await page.request.get(base + '/api/auth/me', { headers: webHeaders })
  const { context } = (await identity.json()).data
  const sessionHeaders = { ...webHeaders, 'X-Canteen-Context': context }
  const cookie = (await page.context().cookies(base + '/api/auth/me')).find(c => c.name === 'canteen_session')
  check('浏览器登录凭据仅在 HttpOnly Cookie 中，脚本存储不留令牌',
    cookie?.httpOnly && cookie.sameSite === 'Strict' && Boolean(context) &&
    await page.evaluate(() => !localStorage.getItem('token') && !sessionStorage.getItem('token') &&
      !localStorage.getItem('user') && !document.cookie.includes('canteen_session=')))
  const peer = await page.context().newPage()
  await peer.goto(base + '/reports')
  await peer.getByRole('button', { name: '生成周报' }).waitFor()
  check('同源新标签页通过服务端恢复会话', peer.url().endsWith('/reports'))
  const resp = await page.request.get(`${base}/api/dashboard/overview`, {
    headers: sessionHeaders,
  })
  const kpis = (await resp.json()).data.kpis
  const expected = `¥${kpis.revenue.value.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}`
  const revenueText = (await page.locator('[data-testid="kpi-value"]').first().textContent()).trim()
  check('页面营收与 API 一致', revenueText === expected, `${revenueText} vs ${expected}`)
  await page.locator('.el-message').first().waitFor({ state: 'hidden', timeout: 10000 })
  await screenshot('dashboard.png')
  const bounds = await page.locator('.plots [data-chart-ready]').evaluateAll(items =>
    items.map(el => ({ bottom: el.getBoundingClientRect().bottom, width: el.clientWidth,
      rendered: Boolean(el.querySelector('canvas')) })))
  check('桌面经营大屏四图完整可见', bounds.length === 4 &&
    bounds.every(item => item.rendered && item.width > 0 && item.bottom <= desktop.height), JSON.stringify(bounds))
  await page.setViewportSize(mobile)
  await page.getByRole('button', { name: '打开导航' }).waitFor()
  await screenshot('dashboard_mobile.png')
  check('手机大屏不横向溢出且保留所有指标', await fits() && await page.getByTestId('kpi-value').count() === 6)
  await page.getByRole('button', { name: '打开导航' }).click()
  await page.locator('.nav-panel .el-menu-item').filter({ hasText: '菜品分析' }).click()
  await page.waitForURL('**/dishes')
  await page.locator('.el-tab-pane:visible .el-table__row').first().waitFor()
  check('手机导航可进入菜品分析', await fits())
  await page.setViewportSize(desktop)
  await page.route('**/api/dashboard/summary', route => route.fulfill({
    status: 503, json: { code: 5000, msg: '模拟临时不可用', data: null },
  }), { times: 1 })
  await page.locator('.el-menu-item:has-text("经营大屏")').first().click()
  await page.getByText('暂时无法显示经营数据').waitFor()
  check('重新进入看板失败时不会展示前次缓存', dashboardRequests === 2 &&
    await page.getByTestId('kpi-value').count() === 0)
  await page.getByRole('button', { name: '重新加载' }).click()
  await page.getByTestId('kpi-value').first().filter({ hasText: expected }).waitFor()
  check('重试只补发一次请求且恢复原有指标', dashboardRequests === 3)

  // 5. 菜品分析：组合 tab 表格 + 散点图
  await page.click('.el-menu-item:has-text("菜品分析")')
  await page.waitForSelector('.el-table__row', { timeout: 30000 })
  await page.waitForSelector('.el-loading-mask', { state: 'detached', timeout: 30000 })
  await page.waitForFunction(() => document.querySelectorAll('canvas').length >= 1, undefined, { timeout: 20000 })
  const rowCount = await page.locator('.el-tab-pane:visible .el-table__row').count()
  check('组合分析表格渲染', rowCount === 10, `每页 ${rowCount} 行`)
  await screenshot('dishes_portfolio.png')
  const allDishes = (await (await page.request.get(base + '/api/analysis/portfolio', {
    headers: sessionHeaders,
  })).json()).data.dishes
  const firstByQty = allDishes.toSorted((a, b) => a.quantity - b.quantity || a.dish_id - b.dish_id)[0]
  const quantityHeader = page.locator('.el-tab-pane:visible th').filter({ hasText: '销量' }).first()
  await quantityHeader.click()
  const firstDish = page.locator('.el-tab-pane:visible button.dish-link').first()
  await firstDish.filter({ hasText: firstByQty.name }).waitFor()
  check('销量排序覆盖全部菜品', (await firstDish.textContent()).trim() === firstByQty.name)
  await quantityHeader.click()
  await quantityHeader.click()

  // 6. 单品抽屉
  await firstDish.focus()
  await firstDish.press('Enter')
  await page.waitForSelector('.el-drawer.rtl', { timeout: 15000 })
  await page.waitForFunction(
    () => document.querySelector('.el-drawer.rtl')?.textContent?.includes('销售趋势'), undefined, { timeout: 15000 })
  check('单品分析抽屉打开', true)
  await screenshot('dish_drawer.png')
  await page.click('.el-drawer__close-btn')

  // 7. 其余三个标签页
  for (const tab of ['浪费分析', '评价分析', '营养结构']) {
    await page.click(`.el-tabs__item:has-text("${tab}")`)
    await page.locator('.el-tab-pane:visible canvas').first().waitFor()
    const canvases = await page.locator('.el-tab-pane:visible canvas').count()
    check(`${tab}标签页图表渲染`, canvases >= 1, `${canvases} 张 canvas`)
  }
  await screenshot('dishes_nutrition.png')

  // 8. 预测备餐页：预置一次单菜品运行后走查渲染
  // 后续对账使用当前页面的会话标识，认证 Cookie 由浏览器上下文附带。
  await page.request.post(`${base}/api/forecast/runs`, {
    headers: sessionHeaders,
    data: { dish_id: 1, horizon: 14 },
  })
  await page.click('.el-menu-item:has-text("预测备餐")')
  await page.waitForSelector('text=Holt-Winters MAE', { timeout: 60000 })
  await page.waitForSelector('.el-loading-mask', { state: 'detached', timeout: 60000 })
  await page.waitForFunction(() => document.querySelectorAll('canvas').length >= 1, undefined, { timeout: 20000 })
  const forecastHistory = await page.locator('.el-table__row').count()
  check('预测页误差对比与历史渲染', forecastHistory >= 1, `${forecastHistory} 条历史`)
  await screenshot('forecast.png')
  await mobileCheck('预测备餐', 'forecast')

  // 9. 菜单优化页：点击发起优化，等待结果
  await page.click('.el-menu-item:has-text("菜单优化")')
  await page.waitForSelector('text=目标权重', { timeout: 20000 })
  await page.click('button:has-text("发起菜单优化")')
  await page.waitForSelector('.el-message--success', { timeout: 120000 })
  await page.waitForSelector('.el-loading-mask', { state: 'detached', timeout: 60000 }).catch(() => {})
  await page.waitForFunction(
    () => document.querySelectorAll('.el-table__row').length >= 100, undefined, { timeout: 30000 })
  check('优化页打分结果渲染', true)
  await screenshot('optimization.png')
  await mobileCheck('菜单优化', 'optimization')

  // 10. 智能助手页（规则模式会话，避免依赖外网）
  const api = async (path, method = 'get', data) => {
    const resp = await page.request[method](`${base}${path}`, {
      headers: sessionHeaders,
      data,
    })
    if (!resp.ok()) throw new Error(`验收请求 ${path} 失败（${resp.status()}）`)
    return resp.json()
  }
  const other = (await api('/api/agent/sessions', 'post', { mode: 'rule', title: '菜单优化与备餐' })).data
  const sess = (await api('/api/agent/sessions', 'post', { mode: 'rule', title: '近期经营复盘' })).data
  // SSE 接口返回事件流，不能按 JSON 解析
  await page.request.post(`${base}/api/agent/sessions/${sess.id}/messages`, {
    headers: sessionHeaders,
    data: { content: '分析菜品结构，有哪些滞销菜' },
  })
  await page.click('.el-menu-item:has-text("智能助手")')
  await page.waitForSelector('[data-testid="agent-tool"]', { timeout: 30000 })
  await page.waitForFunction(
    () => [...document.querySelectorAll('[data-testid="agent-answer"]')].some((n) => n.textContent.includes('滞销')), undefined, { timeout: 30000 })
  check('智能助手历史与工具卡片渲染', true)
  const firstTool = page.getByTestId('agent-tool').first()
  const toggle = firstTool.locator('summary')
  await toggle.focus()
  await toggle.press('Enter')
  check('键盘可展开工具参数和结果摘要', await firstTool.locator('code').last().isVisible() &&
    (await firstTool.innerText()).includes('analyze_portfolio') && (await firstTool.innerText()).includes('结果摘要'))
  await toggle.press('Enter')
  // 页面内再发一条，验证 SSE 流式对话
  await page.fill('textarea[placeholder^="输入问题"]', '看看最近 30 天的经营指标')
  await page.click('button:has-text("发送")')
  await page.waitForFunction(() => {
    const text = document.querySelectorAll('[data-testid="agent-answer"]')[1]?.textContent ?? ''
    const tool = document.querySelectorAll('[data-testid="agent-tool"]')[1]?.textContent ?? ''
    return text.includes('营收') && text.includes('客单价') && !text.includes('▍') && tool.includes('成功')
  }, undefined, { timeout: 60000 })
  check('真实 SSE 返回工具结果、营收和客单价', true)
  await page.waitForSelector('.el-message', { state: 'detached', timeout: 8000 }).catch(() => {})
  await screenshot('agent.png')
  await mobileCheck('智能助手', 'agent')

  await checkStreamStates(page, sess, other, check)

  // 11. 从页面发起真实工具写入。通过页面审批、执行和归档，再从 API 对账。
  await page.getByText(other.title, { exact: true }).first().click()
  await page.getByText('向智能体提问，或用下方示例开始').waitFor()
  const countBefore = (await api('/api/suggestions')).data.total
  await page.fill('textarea[placeholder^="输入问题"]', '帮我创建建议')
  await page.getByRole('button', { name: '发送', exact: true }).click()
  const reply = page.getByTestId('agent-answer').last()
  await reply.filter({ hasText: '已创建建议工单' }).waitFor({ timeout: 60000 })
  const sid = Number((await reply.textContent()).match(/工单 #(\d+)/)?.[1])
  const pathToTicket = '/api/suggestions/' + sid
  const draft = (await api(pathToTicket)).data
  check('助手仅新增一份待审批草稿并关联优化运行',
    (await api('/api/suggestions')).data.total === countBefore + 1 &&
    draft.status === 'draft' && draft.events.length === 1 && draft.run_id > 0)
  await api('/api/suggestions', 'post', {
    type: 'forecast_adjust', title: '复核宫保鸡丁午餐备餐量', content: { dish_id: 1 },
  })
  await page.click('.el-menu-item:has-text("建议工单")')
  const ticket = page.locator('.board .el-card').filter({ hasText: '#' + sid + ' ' })
  await ticket.waitFor()
  check('工单看板分列渲染', await page.locator('.board > div').count() === 5)
  await ticket.click()
  const drawer = page.locator('.el-drawer:visible')
  await drawer.getByText('来源为菜单优化 #' + draft.run_id).waitFor()
  await drawer.getByText('查看原始内容').click()
  check('工单可追溯至优化依据和原始内容', (await drawer.locator('pre').textContent()).includes('reason'))
  await drawer.getByText('查看原始内容').click()
  for (const [label, confirm, note, action, status] of [
    ['采纳', '采纳', '结合档口实际供应情况采纳建议', 'review', 'approved'],
    ['执行登记', '登记', '已登记本轮菜单调整', 'execute', 'in_progress'],
    ['效果评估并闭环', '评估并归档', '继续观察浪费率和满意度', 'evaluate', 'closed'],
  ]) {
    await drawer.getByRole('button', { name: label, exact: true }).click()
    const dialog = page.locator('.el-message-box:visible')
    await dialog.locator('input').fill(note)
    const response = page.waitForResponse(r => r.url().endsWith(pathToTicket + '/' + action) &&
      r.request().method() === 'POST')
    await dialog.getByRole('button', { name: confirm, exact: true }).click()
    const result = await response
    check(label + '后状态正确', result.ok() && (await result.json()).data.status === status)
  }
  await drawer.locator('.el-table__row').nth(3).waitFor()
  const effectRows = await drawer.locator('.el-table__row').count()
  const closed = (await api(pathToTicket)).data
  check('工单在页面和数据库均已闭环，五条事件与效果指标一致',
    closed.status === 'closed' && closed.events.length === 5 &&
    await drawer.locator('.el-timeline-item').count() === closed.events.length &&
    effectRows >= 4 && effectRows === closed.effects.length, effectRows + ' 项指标')
  await screenshot('suggestion_detail.png')
  await drawer.locator('.el-drawer__close-btn').click()
  await drawer.waitFor({ state: 'hidden' })
  await screenshot('suggestions.png')
  await mobileCheck('建议工单', 'suggestions')
  await page.route('**/api/suggestions', route => route.request().method() === 'POST'
    ? route.fulfill({ status: 400, json: { code: 1001, msg: '验收模拟保存失败', data: null } })
    : route.continue())
  await page.getByRole('button', { name: '新建建议' }).click()
  const draftTitle = '测试保留草稿'.repeat(18)
  const input = page.getByPlaceholder('如：汰换滞销菜品干炒牛河')
  await input.fill(draftTitle)
  await page.getByRole('button', { name: '创建草稿' }).click()
  await page.getByText('验收模拟保存失败').waitFor()
  check('拒绝保存后长标题仍可编辑', await input.isEditable() && await input.inputValue() === draftTitle)
  await page.getByRole('button', { name: '取消', exact: true }).click()
  await page.unroute('**/api/suggestions')

  // 12. 报告中心：点击生成周报并渲染 Markdown
  await page.click('.el-menu-item:has-text("报告中心")')
  await page.waitForSelector('text=生成周报', { timeout: 20000 })
  const reportResponse = page.waitForResponse(r =>
    r.url().endsWith('/api/reports/weekly') && r.request().method() === 'POST' && r.ok())
  await page.click('button:has-text("生成周报")')
  const report = (await (await reportResponse).json()).data
  await page.getByText(`周报 #${report.id}`, { exact: true }).waitFor()
  await page.waitForSelector('[data-testid="report-content"] h1', { timeout: 60000 })
  await page.waitForSelector('.el-message', { state: 'detached', timeout: 8000 }).catch(() => {})
  const reportText = await page.locator('[data-testid="report-content"]').textContent()
  check('报告中心生成与渲染', reportText.includes('核心指标') && reportText.includes('营收'))
  await screenshot('reports.png')
  await mobileCheck('报告中心', 'reports')
  const pendingExport = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出 Markdown' }).click()
  const download = await pendingExport
  const bytes = []
  for await (const chunk of await download.createReadStream()) bytes.push(chunk)
  check('导出文件与当前周报正文逐字一致', Buffer.concat(bytes).toString('utf8') === report.content_md)

  // 对真实周报视图穷举良性标签和属性组合，验证展示白名单与可读文本。
  const tags = ['strong', 'em', 'code', 'span', 'aside', 'mark']
  const attrs = ['title', 'class', 'data-note', 'aria-label']
  const specimens = tags.flatMap(tag => attrs.map(attr => ({ tag, attr, label: tag + '-' + attr })))
  const markdown = '# 展示属性校验\n\n' + specimens.map(({ tag, attr, label }) =>
    `<${tag} ${attr}="example">${label}</${tag}>`).join(' ')
  await page.route('**/api/reports/*', async route => {
    if (route.request().method() !== 'GET') return route.continue()
    const original = await route.fetch()
    const body = await original.json()
    body.data.content_md = markdown
    await route.fulfill({ json: body })
  })
  await page.reload()
  const content = page.getByTestId('report-content')
  await content.getByRole('heading', { name: '展示属性校验' }).waitFor()
  const safe = await content.evaluate((root, specimens) => {
    const allowed = new Set(['H1', 'P', 'STRONG', 'EM', 'CODE'])
    const nodes = [...root.querySelectorAll('*')]
    return nodes.every(n => allowed.has(n.tagName) && n.attributes.length === 0) &&
      specimens.every(({ tag, label }) => root.textContent.includes(label) &&
        (!allowed.has(tag.toUpperCase()) || nodes.some(n => n.localName === tag && n.textContent === label)))
  }, specimens)
  check('周报保留正文并净化 24 种格式组合', safe)

  // 13. 数据管理页（只检查界面，避免误触发数据重建）
  await page.click('.el-menu-item:has-text("数据管理")')
  await page.waitForSelector('text=生成模拟经营数据', { timeout: 20000 })
  const dataPageText = await page.locator('.el-main').textContent()
  check('数据管理页渲染', dataPageText.includes('导入 CSV') && dataPageText.includes('模板'))
  await screenshot('data.png')
  await mobileCheck('数据管理', 'data')

  // 拦截所有生成请求，覆盖取消、不同参数和多种失联方式，不能写入验收库。
  const resets = []
  let barrier
  await page.route('**/api/data/generate', async route => {
    resets.push(route.request().postDataJSON())
    const attempt = barrier
    if (!attempt) return route.abort('failed')
    await attempt.promise
    if (typeof attempt.failure === 'number') {
      await route.fulfill({ status: attempt.failure, body: 'Gateway error' })
    } else {
      await route.abort(attempt.failure)
    }
  })
  const resetSwitch = page.getByRole('switch')
  const generate = page.getByRole('button', { name: '生成数据', exact: true })
  const notice = page.getByText('生成结果待确认', { exact: false })
  await page.locator('.el-switch').click()
  await generate.click()
  await page.getByRole('button', { name: '取消', exact: true }).click()
  await page.locator('.el-message-box').waitFor({ state: 'hidden' })
  check('取消重建不触发写请求', resets.length === 0)

  const failures = ['failed', 'timedout', 'connectionreset', 500, 502, 503, 504]
  const unlocked = []
  const mismatches = []
  for (const [i, failure] of failures.entries()) {
    const days = [180, 30, 365][i % 3]
    const seed = [42, 999999, 0, 37][i % 4]
    const fields = page.getByRole('spinbutton')
    for (const [index, value] of [days, seed].entries()) {
      await fields.nth(index).fill(String(value))
      await fields.nth(index).blur()
    }
    if (!await resetSwitch.isChecked()) await page.locator('.el-switch').click()
    barrier = { ...Promise.withResolvers(), failure }
    await generate.click()
    await Promise.all([
      page.waitForRequest(r => r.url().endsWith('/api/data/generate')),
      page.getByRole('button', { name: '重建数据', exact: true }).click(),
    ])
    try {
      await notice.waitFor({ state: 'hidden' })
      if (!await generate.isDisabled() || !await resetSwitch.isDisabled() ||
          !await fields.first().isDisabled() || !await fields.last().isDisabled() ||
          !await page.getByRole('button', { name: '开始导入' }).isDisabled()) unlocked.push(failure)
    } finally {
      barrier.resolve()
    }
    await notice.waitFor()
    await page.locator('.el-message-box').waitFor({ state: 'hidden' })
    const sent = resets[i]
    if (resets.length !== i + 1 || !sent?.reset || sent.days !== days || sent.seed !== seed ||
        sent.end_date !== null || await resetSwitch.isChecked() || !await generate.isEnabled()) {
      mismatches.push(failure)
    }
  }
  check('生成期间锁定参数和其他写入（7 种失败）', !unlocked.length, unlocked.join(', '))
  check('重建响应丢失时提示核对，不重试并取消重建选项（7 种失败）',
    resets.length === failures.length && !mismatches.length, mismatches.join(', '))

  // 14. 退出登录 → 回登录页
  await page.getByRole('button', { name: '账户菜单' }).click()
  await page.click('.el-dropdown-menu__item:has-text("退出登录")')
  await page.waitForURL('**/login', { timeout: 10000 })
  check('退出登录回登录页', page.url().endsWith('/login'))
  await peer.waitForURL('**/login', { timeout: 10000 })
  const signedOut = await page.request.get(base + '/api/auth/me', { headers: webHeaders })
  check('退出后其他标签页同步退出，登录 Cookie 已过期',
    peer.url().endsWith('/login') && signedOut.status() === 401 &&
    !(await page.context().cookies(base + '/api/auth/me')).some(c => c.name === 'canteen_session'))
  await peer.close()
  check('浏览器无未捕获异常', !pageErrors.length, pageErrors.join(' | '))
} finally {
  await browser.close()
}

const failed = results.filter((r) => !r).length
console.log(`\n合计 ${results.length} 项，失败 ${failed} 项；截图目录 ${shotDir}`)
process.exit(failed ? 1 : 0)
