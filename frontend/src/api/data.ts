import { expireLogin, post } from './http'
import { currentSession, sessionHeaders } from '../stores/session'
import type { GenerateResult, ImportResult } from './types'

interface GenerationRequest {
  days: number
  seed: number
  end_date: string | null
  reset: boolean
}

export const generateData = (body: GenerationRequest) =>
  post<GenerateResult>('/api/data/generate', body, {
    timeout: 300_000,
    timeoutErrorMessage: '等待生成结果超时，请先核对经营数据。',
  })

export async function importDataFile(kind: string, file: File, canteenName?: string): Promise<ImportResult> {
  const form = new FormData()
  form.append('kind', kind)
  form.append('file', file)
  if (canteenName) form.append('canteen_name', canteenName)
  return post<ImportResult>('/api/data/import', form)
}

export interface OrderTime {
  order_no: string
  order_id: number
  generation: number
  dining_time: string
  canteen: string
  stall: string
  amount: number
}

export const lookupOrder = (order_no: string) =>
  post<OrderTime>('/api/data/orders/lookup', { order_no })

export const correctOrderTime = (order: OrderTime, dining_time: string) =>
  post<OrderTime>('/api/data/orders/time', {
    order_id: order.order_id, order_no: order.order_no, expected_time: order.dining_time,
    expected_generation: order.generation, dining_time,
  })

export async function downloadTemplate(kind: string): Promise<void> {
  const session = currentSession()
  const resp = await fetch(`/api/data/templates/${kind}`, {
    headers: sessionHeaders(session),
  })
  if (resp.status === 401) expireLogin(session)
  if (!resp.ok) throw new Error(`模板下载失败（HTTP ${resp.status}）`)
  const blob = await resp.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${kind}-template.csv`
  link.click()
  URL.revokeObjectURL(url)
}
