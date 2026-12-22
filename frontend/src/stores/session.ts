import type { UserInfo } from '../api/types'

export interface SessionState {
  token: string
  user: UserInfo | null
}

export function clearSession(storage: Storage) {
  storage.removeItem('token')
  storage.removeItem('user')
}

// 只恢复同时落盘的完整会话。权限始终由服务器校验，浏览器信息只用于页面展示。
export function restoreSession(storage: Storage): SessionState {
  const token = storage.getItem('token')
  const raw = storage.getItem('user')
  if (token?.trim() && raw) {
    try {
      const user = JSON.parse(raw)
      if (Number.isSafeInteger(user?.id) && user.id > 0 &&
          typeof user.username === 'string' && user.username.trim() &&
          typeof user.role === 'string' && user.role.trim()) {
        return { token, user }
      }
    } catch {
      // 损坏、手动修改或旧版本遗留的缓存统一回到登录页。
    }
  }
  if (token !== null || raw !== null) clearSession(storage)
  return { token: '', user: null }
}
