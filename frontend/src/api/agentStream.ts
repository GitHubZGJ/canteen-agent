import type { AgentEvent } from './types'

// SSE 以空行分隔事件，单个 UTF-8 字符、CRLF 和 JSON 均可能跨网络分片。
export async function readAgentStream(
  stream: ReadableStream<Uint8Array>,
  onEvent: (event: AgentEvent) => void,
): Promise<void> {
  const reader = stream.getReader()
  const decoder = new TextDecoder('utf-8', { fatal: true })
  let tail = ''
  let data: string[] = []
  let answered = false

  function line(value: string) {
    if (value.startsWith('data:')) data.push(value.slice(5).replace(/^ /, ''))
    if (value || !data.length) return false
    let event: AgentEvent
    try {
      event = JSON.parse(data.join('\n'))
    } catch {
      throw new Error('助手返回了无法解析的事件，请查看会话历史。')
    }
    data = []
    if (!event || typeof event.type !== 'string') throw new Error('助手事件格式错误。')
    if (event.type === 'error') throw new Error(event.message || '对话处理失败。')
    if (event.type === 'message') answered = Boolean(event.content)
    if (event.type === 'done' && !answered) throw new Error('助手未返回答复，请查看会话历史。')
    onEvent(event)
    return event.type === 'done'
  }

  try {
    for (;;) {
      const { value, done } = await reader.read()
      const chunk = tail + decoder.decode(value, { stream: !done })
      // 保留分片末尾的 CR，等下一个字节判定是否为 CRLF。
      const keepCR = !done && chunk.endsWith('\r')
      const lines = (keepCR ? chunk.slice(0, -1) : chunk).split(/\r\n|\r|\n/)
      tail = (lines.pop() ?? '') + (keepCR ? '\r' : '')
      for (const item of lines) if (line(item)) return
      if (done) {
        if (line(tail) || line('')) return
        throw new Error('对话连接中断，请先查看会话历史，确认操作结果。')
      }
    }
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}
