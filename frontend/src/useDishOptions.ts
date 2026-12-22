import { onMounted, shallowRef } from 'vue'
import { fetchDishOptions } from './api/runs'
import type { DishOption } from './api/types'

export function useDishOptions() {
  const options = shallowRef<DishOption[]>([])
  onMounted(async () => {
    try {
      options.value = await fetchDishOptions()
    } catch {
      // 请求层显示错误，历史运行仍可查看。
    }
  })
  return options
}
