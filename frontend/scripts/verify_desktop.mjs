/** 仅由 desktop/verify.py 启动，连接本次验收副本的 WebView2。 */
import assert from 'node:assert/strict'
import { stat } from 'node:fs/promises'
import path from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { chromium } from 'playwright-core'

const [debug, port, folder, stage, destination] = process.argv.slice(2)
const origin = 'http://127.0.0.1:' + Number(port)
const browser = await chromium.connectOverCDP('http://127.0.0.1:' + Number(debug), { timeout: 15000 })
const page = browser.contexts().flatMap(c => c.pages()).find(p => p.url().startsWith(origin + '/'))
assert.ok(page, '未找到膳见窗口')
page.setDefaultTimeout(12000)
const errors = []
page.on('pageerror', e => errors.push(e.message))
page.on('console', msg => { if (msg.type() === 'error') errors.push(msg.text().slice(0, 280)) })
const passed = s => console.log('[PASS]', s)
const composer = page.locator('#desk-composer')
const button = name => page.getByRole('button', { name, exact: true })
const answer = page.getByTestId('agent-answer')
const key = code => page.keyboard.press(code)
async function sendQuestion(text, check) {
  const n = await answer.count()
  await composer.fill(text)
  await composer.press('Enter')
  await answer.nth(n).waitFor({ timeout: 30000 })
  await page.locator('.reply-actions').nth(n).waitFor()
  const reply = await answer.nth(n).innerText()
  assert.match(reply, check)
  assert.doesNotMatch(reply, /失败|未完成|待核对/)
  return reply
}
const shot = async name => {
  await page.evaluate(() => document.fonts.ready.then(() => undefined))
  await page.screenshot({ path: path.join(folder, name + '.png'), animations: 'disabled', timeout: 6000 })
}
try {
  await composer.waitFor()
  await page.locator('.greeting').waitFor()
  assert.equal(await page.title(), '膳见 · 食堂助手')
  if (stage === 'ready') {
    await page.getByText('今天想先看什么？').waitFor()
    assert.equal(await composer.isEnabled(), true)
    assert.match(await page.locator('.freshness').innerText(), /2026-11-06/)
  }
  if (stage === 'smoke' || stage === 'demo') {
    await page.getByText('今天想先看什么？').waitFor()
    assert.match(await page.locator('.freshness').innerText(), /2026-11-06/)
    assert.equal(await page.locator('.features a').count(), 7)
    await shot('desktop_home')
    passed('示例食堂、7 个经营入口、180 天数据截止日和对话输入框')
  }
  if (stage === 'demo') {
    assert.equal(await page.locator('aside').evaluate(el => el.scrollHeight > el.clientHeight + 1), false)
    await key('Control+b')
    await page.locator('aside').waitFor({ state: 'hidden' })
    await key('Control+b')
    await page.locator('aside').waitFor()
    await key('Control+k')
    const search = page.getByPlaceholder('搜索功能或最近对话')
    await search.fill('不存在的功能 000')
    await page.getByText('没有匹配的功能或对话').waitFor()
    await search.fill('经营大屏')
    await search.press('Enter')
    await page.locator('.dashboard[aria-busy="false"] .plots canvas').first().waitFor()
    const kpi = await page.getByTestId('kpi-value').allInnerTexts()
    assert.equal(kpi.length, 6)
    assert.match(kpi[0], /¥[\d,]+/)
    await shot('desktop_dashboard')
    await button('回到对话').click()
    await composer.waitFor()
    passed('Ctrl+B 折叠与还原、Ctrl+K 搜索空结果、键盘跳转和看板六项指标')

    await button('看经营指标').click()
    assert.match(await composer.inputValue(), /营收/)
    await composer.press('Shift+Enter')
    assert.match(await composer.inputValue(), /\n/)
    await composer.fill('')
    const question = '最近 30 天的营收、客单价和毛利率怎么样？'
    const reply = await sendQuestion(question, /营收.*客单价.*毛利率/)
    assert.ok(reply.replaceAll(',', '').includes(kpi[0].replaceAll(',', '')), '回复与经营大屏金额应相同')
    assert.equal(await page.locator('.thread').first().getAttribute('title'), question)
    assert.equal(await page.locator('h1').first().textContent(), question)
    await page.getByTestId('agent-tool').first().locator('summary').click()
    await page.getByText('query_metrics', { exact: true }).waitFor()
    await page.getByTestId('agent-tool').first().locator('summary').click()
    await shot('desktop_chat')
    await page.getByRole('link', { name: '查看经营大屏' }).click()
    await page.locator('.dashboard .plots').waitFor()
    await button('回到对话').click()
    assert.equal(await answer.first().innerText(), reply)
    passed('快捷问题、Shift+Enter、真实流式会话、自动命名、工具详情、关联看板与营收对账')

    await composer.fill('这是一份未发送的草稿')
    await key('Control+n')
    await page.locator('.greeting').waitFor()
    assert.equal(await composer.inputValue(), '')
    await sendQuestion('哪些菜品有浪费预警？', /浪费率.*预警/)
    await page.getByRole('link', { name: '查看浪费分析' }).click()
    await page.getByRole('tab', { name: '浪费分析', selected: true }).waitFor()
    await key('Control+k')
    await search.fill('客单价')
    await search.press('Enter')
    await answer.first().waitFor()
    assert.equal(await composer.inputValue(), '这是一份未发送的草稿')
    assert.equal(await answer.first().innerText(), reply)
    await composer.fill('')
    await key('Control+n')
    await page.locator('.greeting').waitFor()
    await sendQuestion('请生成最近 7 天的经营周报', /周报已生成/)
    await page.getByRole('link', { name: '打开报告中心' }).click()
    await page.getByTestId('report-content').waitFor()
    assert.match(await page.getByTestId('report-content').innerText(), /周报/)
    await button('回到对话').click()
    await key('Control+n')
    await page.locator('.greeting').waitFor()
    passed('Ctrl+N、会话草稿隔离、历史搜索、预警页签定位及周报入库和展示')

    await key('Control+,')
    const settings = page.getByRole('dialog', { name: '设置' })
    await settings.waitFor()
    await settings.getByRole('tab', { name: '快捷键' }).click()
    assert.equal(await settings.locator('.key-row:visible').count(), 6)
    await settings.getByRole('tab', { name: '模型连接' }).click()
    await settings.getByLabel('服务地址', { exact: true }).fill('http://example.com/v1')
    await button('保存连接').click()
    await page.getByText('请填写 HTTPS 服务地址，HTTP 仅限本机').waitFor()
    await key('Escape')
    await settings.waitFor({ state: 'hidden' })
    await key('Control+,')
    await settings.getByText('备份当前工作区').waitFor()
    await page.locator('.el-message').waitFor({ state: 'hidden' })
    await shot('desktop_settings')
    await key('Escape')
    await settings.waitFor({ state: 'hidden' })
    passed('设置、6 条快捷键、明文远程地址拦截、对话框键盘关闭')
    assert.ok(await page.evaluate(() => !localStorage.getItem('token') && !sessionStorage.getItem('token')
      && !localStorage.getItem('user')), '本机令牌不应写入浏览器存储')
    const backup = await page.evaluate(async () => {
      const { data } = await (await fetch('/api/desktop/session', { method: 'POST' })).json()
      const response = await fetch('/api/desktop/backup', {
        method: 'POST', headers: { Authorization: 'Bearer ' + data.token },
      })
      const bytes = await response.arrayBuffer()
      return [response.status, bytes.byteLength, new TextDecoder().decode(bytes.slice(0, 15))]
    })
    assert.equal(backup[0], 200)
    assert.equal(backup[2], 'SQLite format 3')
    assert.ok(backup[1] > 1000000)
    passed('在线备份返回完整 SQLite 文件，' + backup[1] + ' 字节')
    const prediction = await page.evaluate(async () => {
      const { data } = await (await fetch('/api/desktop/session', { method: 'POST' })).json()
      const res = await fetch('/api/forecast/runs', {
        method: 'POST', headers: { Authorization: 'Bearer ' + data.token,
          'Content-Type': 'application/json' }, body: JSON.stringify({ dish_id: 1, horizon: 14 }),
      })
      return (await res.json()).data
    })
    assert.ok(prediction?.run_id > 0 && prediction.metrics.holt_winters_pairs > 0)
    await page.getByRole('link', { name: '预测备餐' }).click()
    await page.getByText('MAE', { exact: false }).first().waitFor()
    await button('回到对话').click()
    await page.locator('.greeting').waitFor()
    passed('随包 NumPy、pandas、statsmodels 完成 14 天单菜回测并在预测页展示')
  }
  if (stage === 'configure-model' || stage === 'clear-model') {
    const picker = button('选择助手模式')
    const setup = stage === 'configure-model'
    const dialog = page.getByRole('dialog', { name: '设置' })
    if (!setup) {
      assert.match(await picker.innerText(), /本地规则/)
      await picker.click()
      await page.getByRole('menuitem', { name: 'local-test' }).click()
      await sendQuestion('测试服务失败时查询营收', /营收.*订单/)
      assert.match(await page.locator('.warning').innerText(), /降级规则模式/)
      assert.match(await picker.innerText(), /local-test/, '本轮回退后，下轮仍会调用模型')
      await sendQuestion('再次尝试模型服务', /本机模拟服务已回复/)
      passed('模拟 503 触发当轮回退，模型标识保持准确，下一轮恢复')
    }
    await picker.click()
    await page.getByRole('menuitem', { name: '模型设置' }).click()
    await dialog.getByRole('tab', { name: '模型连接', selected: true }).waitFor()
    const password = dialog.getByLabel('API 密钥', { exact: true })
    assert.equal(await password.inputValue(), '')
    if (setup) {
      const modelPort = Number(process.env.DESK_TEST_PORT)
      assert.ok(modelPort > 0 && modelPort < 65536 && process.env.DESK_TEST_TOKEN)
      await dialog.getByLabel('服务地址', { exact: true }).fill('http://127.0.0.1:' + modelPort + '/v1')
      await dialog.getByLabel('模型名称', { exact: true }).fill('local-test')
      await password.fill('含 空格')
      await button('保存连接').click()
      await page.getByText('密钥只能包含可见的 ASCII 字符，不能包含空格').waitFor()
      assert.equal(await button('保存并重启').count(), 0)
      passed('不合规的模型密钥不会进入保存或重启流程')
      await password.fill(process.env.DESK_TEST_TOKEN)
      await button('保存连接').click()
      await button('保存并重启').click()
      passed('确认保存本机模拟连接')
    } else {
      assert.equal(await dialog.getByLabel('模型名称', { exact: true }).inputValue(), 'local-test')
      await button('停用并删除凭据').click()
      await button('停用并重启').click()
      passed('已保存的密钥无回显，确认停用模型')
    }
  }
  if (stage === 'offline-again') {
    const threads = await page.locator('.thread').count()
    await page.locator('.thread').filter({ hasText: '测试服务失败时查询营收' }).click()
    await page.getByText('此对话的模型已停用', { exact: false }).waitFor()
    await composer.fill('停用后查询本地营收')
    await composer.press('Enter')
    await page.locator('.thread').filter({ hasText: '停用后查询本地营收' }).waitFor()
    await page.locator('.reply-actions').first().waitFor()
    assert.equal(await answer.count(), 1)
    assert.match(await answer.first().innerText(), /营收.*客单价/)
    assert.equal(await page.locator('.thread').count(), threads + 1)
    assert.match(await button('选择助手模式').innerText(), /本地规则/)
    passed('停用连接后继续旧模型对话会新建本地会话，原历史不混入')
  }
  if (stage.startsWith('export-')) {
    const cdp = await browser.newBrowserCDPSession()
    await cdp.send('Browser.setDownloadBehavior', { behavior: 'default' })
    if (stage === 'export-db') {
      await key('Control+,')
      await button('另存为备份').click()
    } else if (stage === 'export-csv') {
      await page.getByRole('link', { name: '数据管理', exact: true }).click()
      await button('下载 dishes 模板').click()
    } else {
      await page.getByRole('link', { name: '报告中心', exact: true }).click()
      await page.locator('.reports').waitFor()
      if (!await page.locator('.report-rows .history-entry').count()) {
        await page.getByRole('button', { name: /生成周报/ }).click()
      }
      await page.getByTestId('report-content').waitFor()
      await button('导出 Markdown').click()
    }
    let bytes = 0
    for (let attempt = 0; attempt < 145 && !bytes; attempt++) {
      bytes = (await stat(destination).catch(() => null))?.size ?? 0
      if (!bytes) await delay(200)
    }
    assert.ok(bytes, stage + ' 未写入文件')
    if (stage === 'export-db') await key('Escape')
    else await button('回到对话').click()
    await composer.waitFor()
  }
  if (stage.startsWith('switch-')) {
    const dest = stage === 'switch-personal' ? '我的食堂' : '示例食堂'
    await button('切换工作区').click()
    await page.getByRole('menuitem', { name: dest }).click()
    await page.locator('.el-message-box').getByRole('button', { name: '切换工作区' }).click()
    passed('提交切换至' + dest)
  }
  if (stage === 'personal') {
    await page.getByText('从你的食堂数据开始').waitFor()
    assert.match(await page.locator('.identity').innerText(), /我的食堂/)
    assert.equal(await page.locator('.thread').count(), 0)
    await shot('desktop_personal')
    await button('管理数据').click()
    await page.getByText('导入 CSV', { exact: true }).waitFor()
    const upload = async (name, data) => {
      await page.locator('input[type=file]').setInputFiles({
        name, mimeType: 'text/csv', buffer: Buffer.from(data, 'utf8'),
      })
      await button('开始导入').click()
    }
    await page.getByLabel('归属食堂', { exact: true }).fill('北苑食堂')
    await upload('菜品.csv', 'stall_name,name,price,cost\n面食,青菜面,9.50,3\n无效档口,错误行,0,5\n')
    await page.getByText('已建立 1 个档口', { exact: false }).waitFor()
    await page.getByText('共 2 行：成功 1 行，未导入 1 行').waitFor()
    await page.locator('.el-select').first().click()
    await page.getByRole('option', { name: /订单（每行/ }).click()
    await upload('订单.csv', 'order_no,stall_name,dish_name,quantity,dining_time\nN01,面食,青菜面,3,2026-10-02 12:00:00\nN02,面食,青菜面,1,2099-10-02 12:00:00\n')
    await page.getByText(/就餐日期不能晚于当前营业日/).waitFor()
    await button('更正订单时间').click()
    await page.getByLabel('原订单号', { exact: true }).fill('N01')
    await button('查询订单').click()
    await page.getByText(/原时间.*2026-10-02/).waitFor()
    await page.getByLabel('更正后的就餐时间').fill('2026-10-03 12:00:00')
    await button('保存更正').click()
    await page.locator('.el-message-box').getByRole('button', { name: '确认更正' }).click()
    await page.getByText(/订单时间已更正为 2026-10-03/).waitFor()
    passed('未来订单被逐行拒绝，按编号核对旧时间并更正成功')
    const kind = async name => {
      await page.locator('.el-select').first().click()
      await page.getByRole('option', { name }).click()
    }
    const reviews = 'stall_name,dish_name,rating,content,created_at\n面食,青菜面,5,很好,2026-10-03\n面食,青菜面,0,偏咸,2026-10-03\n'
    await kind('评价')
    await upload('评价.csv', reviews)
    await page.getByText(/字段 rating/).waitFor()
    await kind(/订单（每行/)
    await kind('评价')
    await upload('评价修正.csv', reviews.replace(',0,', ',1,'))
    await page.getByText(/评价已导入，未重复计分/).waitFor()
    await page.getByText('共 2 行：成功 1 行，未导入 1 行').waitFor()
    passed('修正后整份重传，跳过已保存评价')
    await button('回到对话').click()
    await page.locator('.greeting').waitFor()
    await page.getByText('数据截至 2026-10-03', { exact: false }).waitFor()
    const result = await sendQuestion('核对刚导入的营收', /营收 ¥28\.5.*订单 1 单/)
    assert.match(result, /2026-10-03/)
    await sendQuestion('最近 7 天的经营指标，不要创建建议工单。', /2026-09-27～2026-10-03.*满意度 3/)
    await sendQuestion('不要生成周报。', /未写入经营记录/)
    passed('七天区间与满意度正确，否定指令不写工单或周报')
    await key('Control+n')
    await page.locator('.greeting').waitFor()
    passed('空白工作区导入菜品和订单，无效行不建档，助手核对 3 份 × 9.50 元')
  }
  if (stage === 'reopen') {
    await page.getByText('今天想先看什么？').waitFor()
    assert.match(await page.locator('.identity').innerText(), /示例食堂/)
    assert.equal(await page.locator('.thread').count(), 3)
    await page.locator('.thread').filter({ hasText: '客单价' }).click()
    assert.match(await answer.first().innerText(), /营收.*毛利率/)
    assert.match(await page.getByTestId('agent-tool').first().innerText(), /成功/)
    await key('Control+n')
    await page.locator('.greeting').waitFor()
    passed('重启后恢复工作区、三段会话及工具审计')
  }
  assert.deepEqual(errors, [])
} catch (error) {
  console.error('页面错误', errors)
  console.error((await page.locator('body').innerText({ timeout: 2000 }).catch(() => '')).slice(0, 500))
  await shot('desktop_failure').catch(() => {})
  throw error
} finally {
  await browser.close()
}
