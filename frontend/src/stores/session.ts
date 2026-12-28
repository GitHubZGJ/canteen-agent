import type { UserInfo } from '../api/types'

// Web 只持有与 Cookie 绑定的页面标识，桌面令牌只在当前窗口的内存中生效。
export interface SessionState {
  user: UserInfo | null
  context: string
  token: string
}

let active: SessionState = { user: null, token: '', context: '' }
export const currentSession = () => active

export function clearSession() {
  active = { user: null, token: '', context: '' }
}

export function discardLegacyLogin(storage: Pick<Storage, 'removeItem'>) {
  storage.removeItem('token')
  storage.removeItem('user')
}

function checkedUser(user: UserInfo) {
  if (!Number.isSafeInteger(user?.id) || user.id < 1 || typeof user.username !== 'string' ||
      !user.username.trim() || !['admin', 'manager', 'viewer'].includes(user.role)) {
    throw new Error('登录身份无效')
  }
  return { id: user.id, username: user.username, role: user.role }
}

export function browserSession(user: UserInfo, context: string) {
  if (typeof context !== 'string' || !/^[a-f0-9]{64}$/.test(context)) throw new Error('会话标识无效')
  active = { user: checkedUser(user), context, token: '' }
}

export function desktopSession(user: UserInfo, token: string) {
  if (typeof token !== 'string' || !token.trim()) throw new Error('本机工作区未授权')
  active = { user: checkedUser(user), token, context: '' }
}

export function sessionHeaders(session = active): Record<string, string> {
  if (session.token) return { Authorization: 'Bearer ' + session.token }
  const headers: Record<string, string> = { 'X-Canteen-Client': 'web' }
  if (session.context) headers['X-Canteen-Context'] = session.context
  return headers
}

export async function restoreSession(request: typeof fetch = fetch): Promise<void> {
  const initial = active
  const response = await request('/api/auth/me', {
    credentials: 'same-origin', cache: 'no-store', headers: { 'X-Canteen-Client': 'web' },
    signal: AbortSignal.timeout(15000),
  })
  if (initial !== active) return
  if (response.status === 401) {
    clearSession()
    return
  }
  if (!response.ok) throw new Error('暂时无法确认登录状态')
  const { data } = await response.json()
  if (initial === active) browserSession(data, data?.context)
}

// 订阅与发送共用一个实例，BroadcastChannel 不会通知发起登录的窗口自身。
let accountChanges: BroadcastChannel | undefined

export function listenForSessionChanges(reload: () => void) {
  if (typeof BroadcastChannel === 'undefined') return
  accountChanges ??= new BroadcastChannel('canteen-account-changed')
  accountChanges.onmessage = reload
}

export function notifySessionChange() {
  accountChanges?.postMessage('changed')
}
