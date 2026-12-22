import { expireLogin, get, post } from './http'
import { readAgentStream } from './agentStream'
import type { AgentEvent, AgentMessages, AgentSessionInfo } from './types'

export const fetchAgentSessions = () => get<AgentSessionInfo[]>('/api/agent/sessions')
export const createAgentSession = (body: object = { mode: 'auto' }) =>
  post<AgentSessionInfo>('/api/agent/sessions', body)
export const fetchAgentMessages = (id: number) =>
  get<AgentMessages>(`/api/agent/sessions/${id}/messages`)

// SSE 流：EventSource 无法带 Authorization 头，改用 fetch 读流
export async function streamAgentMessage(
  sessionId: number,
  content: string,
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const token = localStorage.getItem('token') || ''
  const resp = await fetch(`/api/agent/sessions/${sessionId}/messages`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify({ content }),
    signal,
  })
  if (!resp.ok || !resp.body) {
    if (resp.status === 401) expireLogin(token)
    const body = await resp.json().catch(() => null)
    throw new Error(body?.msg || `请求失败（HTTP ${resp.status}）`)
  }
  await readAgentStream(resp.body, onEvent)
}
