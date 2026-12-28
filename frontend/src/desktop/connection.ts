import { reactive, type InjectionKey } from 'vue'
import type { UserInfo } from '../api/types'
import type { Conversation } from '../useConversation'
import { desktopSession, sessionHeaders } from '../stores/session'

type Profile = 'demo' | 'personal'
interface Session {
  token: string
  user: UserInfo
  profile: Profile
  model: string
  endpoint: string
  modelUnavailable: boolean
}

export const desk = reactive({
  profile: 'demo' as Profile, model: '', endpoint: '', modelUnavailable: false, latest: null as string | null,
})
export const conversationKey: InjectionKey<Conversation> = Symbol('conversation')
export const settingsKey: InjectionKey<() => void> = Symbol('settings')

interface Bridge {
  postMessage(value: string): void
  addEventListener(key: 'message', listener: (event: MessageEvent) => void): void
  removeEventListener(key: 'message', listener: (event: MessageEvent) => void): void
}

export const bridge = (window as Window & { chrome?: { webview?: Bridge } }).chrome?.webview

export function command(action: 'dataFolder' | 'switch' | 'saveModel' | 'clearModel', data = {}) {
  if (!bridge) throw new Error('需要在膳见桌面窗口中执行此操作')
  bridge.postMessage(JSON.stringify({ action, ...data }))
}

export async function connect() {
  const response = await fetch('/api/desktop/session', { method: 'POST', cache: 'no-store' })
  if (!response.ok) throw new Error('本机工作区未启动')
  const { data }: { data: Session } = await response.json()
  desktopSession(data.user, data.token)
  Object.assign(desk, { profile: data.profile, model: data.model, endpoint: data.endpoint,
    modelUnavailable: data.modelUnavailable })
  await refreshStatus()
  document.title = '膳见 · 食堂助手'
}

export async function refreshStatus() {
  const response = await fetch('/api/desktop/status', {
    headers: sessionHeaders(),
  })
  if (!response.ok) throw new Error('无法读取当前工作区')
  desk.latest = (await response.json()).data.latest
}

export async function downloadBackup() {
  const response = await fetch('/api/desktop/backup', {
    method: 'POST', headers: sessionHeaders(),
  })
  if (!response.ok || !response.headers.get('content-type')?.startsWith('application/octet-stream')) {
    throw new Error('备份失败，请确认磁盘空间充足后再试')
  }
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = '膳见-' + (desk.profile === 'demo' ? '示例食堂' : '我的食堂') + '-' +
    new Date().toISOString().slice(0, 10) + '.db'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}
