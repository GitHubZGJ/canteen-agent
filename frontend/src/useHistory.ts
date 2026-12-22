import { onMounted, ref, shallowRef } from 'vue'
import { latestRequest } from './latestRequest'

// 列表和详情各自只提交最近的请求。生成期间保留当前选择，成功后切到新记录。
export function useHistory<Row extends { id: number }, Detail>(
  getRows: () => Promise<Row[]>,
  getDetail: (id: number) => Promise<Detail>,
) {
  const rows = shallowRef<Row[]>([])
  const detail = shallowRef<Detail | null>(null)
  const loading = ref(false)
  const saving = ref(false)
  const beginList = latestRequest()
  const beginDetail = latestRequest()

  async function open(row: Row) {
    if (saving.value) return
    const active = beginDetail()
    try {
      const data = await getDetail(row.id)
      if (active()) detail.value = data
    } catch {
      // 网络层已提示错误，保留最后一次成功打开的详情。
    }
  }

  async function refresh(initial = false) {
    const active = beginList()
    try {
      const data = await getRows()
      if (!active()) return
      rows.value = data
      if (initial && data.length && !detail.value) await open(data[0])
    } catch {
      // 保留可用的列表，刷新失败不改变生成结果。
    }
  }

  async function save(task: () => Promise<Detail>) {
    if (saving.value) return false
    saving.value = true
    beginDetail()
    try {
      detail.value = await task()
      await refresh()
      return true
    } catch {
      return false
    } finally {
      saving.value = false
    }
  }

  onMounted(async () => {
    loading.value = true
    await refresh(true)
    loading.value = false
  })
  return { rows, detail, loading, saving, open, save }
}
