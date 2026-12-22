// 独立基准服务由 backend/scripts/benchmark_workflows.py 启动。
import { chromium } from 'playwright-core'
import { performance } from 'node:perf_hooks'
import assert from 'node:assert/strict'

const [base, scenario, count] = process.argv.slice(2)
const browser = await chromium.launch({ channel: 'msedge', headless: true })
const times = []
try {
  for (let i = 0; i < Number(count); i++) {
    const context = await browser.newContext()
    try {
      const page = await context.newPage()
      const startLogin = performance.now()
      const auth = await page.request.post(base + '/api/auth/login', {
        data: { username: 'admin', password: 'Admin@123' },
      })
      assert.equal(auth.status(), 200)
      const { token, user } = (await auth.json()).data
      await context.addInitScript(({ token, user }) => {
        localStorage.setItem('token', token)
        localStorage.setItem('user', JSON.stringify(user))
      }, { token, user })
      const startPage = performance.now()
      await page.goto(base + '/dashboard')
      await page.waitForFunction(() =>
        document.querySelector('[data-testid="kpi-value"]')?.textContent.includes('¥') &&
        document.querySelectorAll('canvas').length >= 4 && !document.querySelector('.el-loading-mask'))
      if (scenario === 'mixed') {
        const headers = { Authorization: 'Bearer ' + token }
        const post = async (path, data) => {
          const resp = await page.request.post(base + path, { headers, data })
          assert.equal(resp.status(), 200)
          return resp
        }
        const forecast = await (await post('/api/forecast/runs', { dish_id: 1, horizon: 14 })).json()
        const detail = await page.request.get(base + '/api/forecast/runs/' + forecast.data.run_id, { headers })
        assert.equal((await detail.json()).data.series.length, 3)
        const session = await (await post('/api/agent/sessions', { mode: 'rule' })).json()
        const stream = await post('/api/agent/sessions/' + session.data.id + '/messages', { content: '经营指标' })
        assert.match(await stream.text(), /"type": "done"/)
        await page.getByText('报告中心', { exact: true }).first().click()
        const generated = page.waitForResponse(r => r.url().endsWith('/api/reports/weekly') && r.status() === 200)
        await page.getByRole('button', { name: '生成周报' }).click()
        const weekly = (await (await generated).json()).data
        await page.getByText(`周报 #${weekly.id}`, { exact: true }).waitFor()
        await page.locator('[data-testid="report-content"] h1').waitFor()
      }
      times.push(performance.now() - (scenario === 'mixed' ? startLogin : startPage))
    } finally {
      await context.close()
    }
  }
  console.log(JSON.stringify(times))
} finally {
  await browser.close()
}
