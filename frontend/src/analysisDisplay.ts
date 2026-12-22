import type { DishStat } from './api/types'

export const dishTooltip = {
  renderMode: 'richText' as const,
  formatter: (p: unknown) => {
    const v = (p as { value: [number, number, number, string] }).value
    return `${v[3]}\n销量：${v[0]}　毛利率：${v[1]}%\n营收：¥${v[2].toLocaleString()}`
  },
}

export function errorReduction(actual: number, baseline: number): number | null {
  return baseline > 0 ? (baseline - actual) / baseline : null
}

export function changeColor(delta: number | null, lowerIsBetter = false) {
  if (delta === null || delta === 0) return 'var(--muted)'
  return (lowerIsBetter ? delta < 0 : delta > 0) ? '#077061' : '#b23b38'
}

export interface DishSort {
  prop: 'quantity' | 'revenue'
  order: 'ascending' | 'descending' | null
}

export function dishPage(dishes: DishStat[], sort: DishSort, page: number, size: number) {
  const direction = sort.order === 'ascending' ? 1 : -1
  const rows = sort.order ? [...dishes].sort((a, b) =>
    direction * (a[sort.prop] - b[sort.prop]) || a.dish_id - b.dish_id) : dishes
  return rows.slice((page - 1) * size, page * size)
}
