import { onScopeDispose, ref, shallowRef } from 'vue'
import type { DateRange } from './api/types'
import { latestRequest } from './latestRequest.ts'
import { useAppStore } from './stores/app.ts'

// 看板默认按最新经营日读取，菜品页可沿用已确认的日期。切换路由时作废仍在等待的响应。
export function useRangeQuery<T>(
  fetchData: (params?: DateRange) => Promise<T>,
  periodOf: (response: T) => DateRange,
  options: { inheritRange?: boolean; initial?: Promise<T | null> } = {},
) {
  const store = useAppStore()
  const range = ref<[string, string] | null>(
    options.inheritRange && store.start ? [store.start, store.end] : null,
  )
  const data = shallowRef<T | null>(null)
  const loading = ref(true)
  const begin = latestRequest()
  let initial = options.initial
  onScopeDispose(() => { begin() })

  async function loadAll() {
    const current = begin()
    const pending = initial
    initial = undefined
    loading.value = true
    try {
      const params = range.value ? { start: range.value[0], end: range.value[1] } : undefined
      const response = await (pending ?? fetchData(params))
      if (!current() || !response) return
      const { start, end } = periodOf(response)
      data.value = response
      range.value = [start, end]
      store.setRange(start, end)
    } catch {
      if (!current()) return
      // 请求层已提示错误，日期控件必须与仍在展示的结果保持一致。
      const shown = data.value && periodOf(data.value)
      range.value = shown ? [shown.start, shown.end] : null
    } finally {
      if (current()) loading.value = false
    }
  }

  return { data, range, loading, loadAll }
}
