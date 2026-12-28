import axios, { type AxiosRequestConfig } from 'axios'
import { ElMessage } from 'element-plus'
import { clearSession, currentSession, sessionHeaders, type SessionState } from '../stores/session'

export interface ApiResult<T> {
  code: number
  msg: string
  data: T
}

const http = axios.create({ baseURL: '', timeout: 120000 })

const requests = new WeakMap<object, SessionState>()

export function expireLogin(session?: SessionState) {
  if (!session?.user || currentSession() !== session) return
  clearSession()
  if (session.token) window.location.reload()
  else window.location.replace('/login')
}

http.interceptors.request.use((config) => {
  if (new URL(config.url || '', location.href).origin !== location.origin) {
    throw new Error('仅允许同源 API 请求')
  }
  const session = currentSession()
  requests.set(config, session)
  config.headers.set(sessionHeaders(session))
  return config
})

http.interceptors.response.use(
  (response) => {
    const body = response.data as ApiResult<unknown>
    if (body.code !== 0) {
      ElMessage.error(body.msg || '请求失败')
      return Promise.reject(new Error(body.msg))
    }
    return response
  },
  (error) => {
    const body = error.response?.data as ApiResult<unknown> | undefined
    const msg = body?.msg || error.message || '网络错误'
    if (error.response?.status === 401) {
      expireLogin(requests.get(error.config))
    }
    ElMessage.error(msg)
    return Promise.reject(error)
  },
)

// 统一解包 Result，业务代码只拿 data
export async function get<T>(url: string, params?: object): Promise<T> {
  const resp = await http.get<ApiResult<T>>(url, { params })
  return resp.data.data
}

export async function post<T>(
  url: string, data?: object, options?: Pick<AxiosRequestConfig, 'timeout' | 'timeoutErrorMessage'>,
): Promise<T> {
  const resp = await http.post<ApiResult<T>>(url, data, options)
  return resp.data.data
}
