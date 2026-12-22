// 使用可控延迟验证真实页面。只有这两种故障流由页面本地模拟，不向模型或业务接口写入。
export async function checkStreamStates(page, current, other, check) {
  const textarea = page.locator('textarea[placeholder^="输入问题"]')
  const send = page.getByRole('button', { name: '发送', exact: true })
  const answer = page.getByTestId('agent-answer').last()
  const card = page.getByTestId('agent-tool').last()

  const delayed = '**/api/agent/sessions/' + other.id + '/messages'
  let release
  const gate = new Promise(resolve => { release = resolve })
  await page.route(delayed, async route => {
    const response = await route.fetch()
    await gate
    await route.fulfill({ response })
  })
  const pending = page.waitForRequest(delayed)
  await page.getByText(other.title, { exact: true }).first().click()
  await pending
  await page.getByText(current.title, { exact: true }).first().click()
  await answer.filter({ hasText: '营收' }).waitFor()
  const finished = page.waitForResponse(delayed)
  release()
  await (await finished).finished()
  await page.unroute(delayed)
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  check('先选中的会话晚到时不覆盖新会话', (await answer.textContent()).includes('营收'))

  for (const disconnect of [false, true]) {
    await page.evaluate(() => {
      const original = window.fetch
      window.fetch = (input, init) => {
        if (!String(input).endsWith('/messages') || init?.method !== 'POST') return original(input, init)
        window.fetch = original
        return Promise.resolve(new Response(new ReadableStream({
          start(controller) {
            window.sendTestEvent = event => {
              if (event === null) return controller.close()
              const text = 'data: ' + JSON.stringify(event) + '\r\n\r\n'
              controller.enqueue(new TextEncoder().encode(text))
            }
            window.sendTestEvent({ type: 'tool_call', tool: 'test_delayed', args: {} })
          },
        }), { headers: { 'Content-Type': 'text/event-stream' } }))
      }
    })
    await textarea.fill('演示流状态')
    await send.click()
    await card.filter({ hasText: '调用中' }).waitFor({ timeout: 5000 })
    if (disconnect) {
      await page.evaluate(() => window.sendTestEvent(null))
      await card.filter({ hasText: '结果待核对' }).waitFor()
      check('断流后结束等待并提示核对历史', (await answer.textContent()).includes('核对操作结果'))
      continue
    }
    await page.evaluate(() => window.sendTestEvent({
      type: 'tool_result', tool: 'test_delayed', status: 'ok', latency_ms: 30, summary: '已完成',
    }))
    await card.filter({ hasText: '成功' }).waitFor({ timeout: 5000 })
    await page.evaluate(() => window.sendTestEvent({ type: 'message', content: '分段答复' }))
    await answer.filter({ hasText: '分段答复' }).waitFor({ timeout: 5000 })
    check('收到终止事件前已展示工具和内容', (await answer.textContent()).includes('▍'))
    await page.evaluate(() => window.sendTestEvent({ type: 'done', message_id: 1, mode: 'rule' }))
    await page.waitForFunction(() => !document.querySelector('[data-testid="agent-answer"]:last-child span'))
  }
}
