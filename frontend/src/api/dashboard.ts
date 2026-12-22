import { get } from './http'
import type { Heatmap, Overview, RankItem, TrendItem } from './types'

export type Dashboard = { overview: Overview; trend: TrendItem[]; ranking: RankItem[]; heatmap: Heatmap }

export const fetchDashboard = (params?: object) => get<Dashboard>('/api/dashboard/summary', params)
