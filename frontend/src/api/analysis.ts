import { get } from './http'
import type {
  DishDetail,
  NutritionAnalysis,
  Portfolio,
  ReviewsAnalysis,
  WasteAnalysis,
} from './types'

export const fetchAnalysis = (params?: object) =>
  get<{ portfolio: Portfolio; waste: WasteAnalysis; reviews: ReviewsAnalysis; nutrition: NutritionAnalysis }>(
    '/api/analysis/summary', params,
  )
export const fetchDishDetail = (id: number, params?: object) =>
  get<DishDetail>(`/api/dishes/${id}/analysis`, params)
