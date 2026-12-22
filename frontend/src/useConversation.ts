import { ElMessage } from 'element-plus'
import { nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { createAgentSession, fetchAgentMessages, fetchAgentSessions, streamAgentMessage } from './api/agent'
import type { AgentEvent, AgentSessionInfo, ToolCallInfo } from './api/types'
import { latestRequest } from './latestRequest'

export interface UiMessage {
  role: 'user' | 'assistant'
  content: string
  toolCalls: ToolCallInfo[]
  streaming?: boolean
  fallback?: string
}

export function useConversation(desktop = false) {
  const sessions = ref<AgentSessionInfo[]>([])
  const current = ref<AgentSessionInfo | null>(null)
  const messages = ref<UiMessage[]>([])
  const input = ref('')
  const sending = ref(false)
  const loading = ref(false)
  const creating = ref(false)
  const newMode = ref<'rule' | 'auto'>(desktop ? 'rule' : 'auto')
  const chatBox = ref<HTMLDivElement>()
  const drafts = new Map<number, string>()
  const beginOpen = latestRequest()
  let cancellation: AbortController | undefined
  let disposed = false
  onBeforeUnmount(() => {
    disposed = true
    beginOpen()
    cancellation?.abort()
  })

  function bindChatBox(element: unknown) {
    chatBox.value = element instanceof HTMLDivElement ? element : undefined
  }

  function scrollDown() {
    nextTick(() => {
      if (chatBox.value) chatBox.value.scrollTop = chatBox.value.scrollHeight
    })
  }

  function select(session: AgentSessionInfo | null) {
    const previous = current.value?.id ?? 0
    if (input.value) drafts.set(previous, input.value)
    else drafts.delete(previous)
    current.value = session
    input.value = drafts.get(session?.id ?? 0) ?? ''
    messages.value = []
  }

  function startDraft() {
    if (sending.value || creating.value || (loading.value && !current.value)) return
    beginOpen()
    loading.value = false
    if (current.value) select(null)
  }

  async function openSession(session: AgentSessionInfo) {
    if (sending.value || creating.value) return
    const active = beginOpen()
    select(session)
    loading.value = true
    try {
      const data = await fetchAgentMessages(session.id)
      if (!active()) return
      messages.value = data.messages
        .filter(m => m.role !== 'tool' && (m.content || m.tool_calls?.length))
        .map(m => ({ role: m.role as 'user' | 'assistant', content: m.content, toolCalls: m.tool_calls || [] }))
      scrollDown()
    } catch {
      if (active()) select(null)
    } finally {
      if (active()) loading.value = false
    }
  }

  async function create(title?: string) {
    if (creating.value || sending.value || loading.value) return
    creating.value = true
    try {
      const session = await createAgentSession({ mode: newMode.value, title })
      if (disposed) return
      sessions.value = [session, ...sessions.value].slice(0, 30)
      if (title) input.value = ''
      select(session)
      return session
    } catch {
      // 会话创建失败时保留输入与原会话。
    } finally {
      creating.value = false
    }
  }

  async function newSession() { await create() }

  async function send() {
    const text = input.value.trim()
    if (!text || sending.value || loading.value || creating.value || disposed) return
    if (!current.value && desktop) {
      const title = Array.from(text.replace(/\s+/g, ' ')).slice(0, 48).join('')
      if (!await create(title)) return
    }
    const session = current.value
    if (!session || disposed) return
    input.value = ''
    drafts.delete(session.id)
    sending.value = true
    messages.value.push({ role: 'user', content: text, toolCalls: [] })
    const assistant = reactive<UiMessage>({ role: 'assistant', content: '', toolCalls: [], streaming: true })
    messages.value.push(assistant)
    scrollDown()
    cancellation = new AbortController()
    try {
      await streamAgentMessage(session.id, text, (event: AgentEvent) => {
        if (event.type === 'mode') {
          // done.mode 描述本轮答案来源。模型失败后的本地回退不会修改下轮使用的连接。
          session.mode = event.mode
        } else if (event.type === 'tool_call') {
          assistant.toolCalls.push({
            tool: event.tool, args: event.args, status: 'running', latency_ms: 0, summary: '',
          })
        } else if (event.type === 'tool_result') {
          const target = [...assistant.toolCalls].reverse()
            .find(t => t.tool === event.tool && t.status === 'running')
          if (target) {
            target.status = event.status
            target.latency_ms = event.latency_ms
            target.summary = event.summary
          }
        } else if (event.type === 'message') {
          assistant.content = event.content
        } else if (event.type === 'fallback') {
          assistant.fallback = event.reason
        }
        scrollDown()
      }, cancellation.signal)
    } catch (err) {
      if (disposed) return
      const reason = cancellation.signal.aborted ? '已停止接收，已提交的操作仍可能生效。' : (err as Error).message
      if (!cancellation.signal.aborted) ElMessage.error(reason)
      assistant.fallback = reason
      assistant.content ||= '对话未完成，请查看会话历史并核对操作结果。'
      for (const tool of assistant.toolCalls) {
        if (tool.status === 'running') tool.status = 'unknown'
      }
    } finally {
      assistant.streaming = false
      sending.value = false
      cancellation = undefined
      scrollDown()
    }
  }

  onMounted(async () => {
    const active = beginOpen()
    loading.value = true
    try {
      const results = await fetchAgentSessions()
      if (!active()) return
      sessions.value = results
      if (!desktop && sessions.value.length) await openSession(sessions.value[0])
    } catch {
      // 请求层已显示错误，可重新创建会话。
    } finally {
      if (active()) loading.value = false
    }
  })

  return { sessions, current, messages, input, sending, loading, creating, newMode,
    bindChatBox, openSession, newSession, startDraft, send, stop: () => cancellation?.abort(), scrollDown }
}

export type Conversation = ReturnType<typeof useConversation>
