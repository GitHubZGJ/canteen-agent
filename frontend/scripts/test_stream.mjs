import assert from 'node:assert/strict'
import test from 'node:test'
import { readAgentStream } from '../src/api/agentStream.ts'
import { latestRequest } from '../src/latestRequest.ts'

const bytes = (value) => new TextEncoder().encode(value)
const message = { type: 'message', content: '食堂营收 ¥123.00 🍜' }
const done = { type: 'done', message_id: 23, mode: 'rule' }

function read(chunks, onEvent) {
  return readAgentStream(new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk)
      controller.close()
    },
  }), onEvent)
}

test('任意字节边界、换行约定和末尾空行都还原相同的助手事件', async () => {
  for (const nl of ['\n', '\r', '\r\n']) {
    for (const suffix of ['', nl, nl + nl]) {
      const text = [': keep-alive', '', 'data: {"type":"message",',
        'data:"content":' + JSON.stringify(message.content) + '}', '',
        'data: ' + JSON.stringify(done)].join(nl) + suffix
      const data = bytes(text)
      for (let i = 0; i <= data.length; i++) {
        const events = []
        await read([data.slice(0, i), data.slice(i)], e => events.push(e))
        assert.deepEqual(events, [message, done])
      }
      const events = []
      await read(Array.from(data, v => Uint8Array.of(v)), e => events.push(e))
      assert.deepEqual(events, [message, done])
    }
  }
})

test('无终止事件、无答复、损坏事件和回调异常均不能伪装为成功', async () => {
  const frame = event => bytes('data: ' + JSON.stringify(event) + '\n\n')
  for (const chunks of [[], [frame(message)], [frame(done)], [bytes('data: {')],
    [frame({ type: 'error', message: '服务端失败' })], [bytes('data: null\n\n')]]) {
    await assert.rejects(read(chunks, () => {}))
  }
  await assert.rejects(read([frame(message), frame(done)], () => { throw new Error('渲染异常') }), /渲染异常/)
})

test('请求以任意顺序完成时只有最后一次选择可以更新页面', () => {
  for (let size = 1; size < 60; size++) {
    const start = latestRequest()
    const requests = Array.from({ length: size }, () => start())
    for (let shift = 0; shift < size; shift++) {
      let shown
      for (let i = 0; i < size; i++) {
        const index = (i + shift) % size
        if (requests[index]()) shown = index
      }
      assert.equal(shown, size - 1)
    }
  }
})
