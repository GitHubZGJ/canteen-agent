<script lang="ts">
import { PieChart, ScatterChart } from 'echarts/charts'
import { MarkLineComponent } from 'echarts/components'
import { use } from 'echarts/core'

use([PieChart, ScatterChart, MarkLineComponent])
</script>

<script setup lang="ts">
import {
  ElAlert, ElCard, ElCol, ElDatePicker, ElPagination, ElProgress, ElRow, ElTabPane, ElTable,
  ElTableColumn, ElTabs, ElTag,
} from 'element-plus'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { dishPage, dishTooltip, type DishSort } from '../analysisDisplay'
import type { EChartsOption } from 'echarts'
import { fetchAnalysis } from '../api/analysis'
import type { DishStat } from '../api/types'
import { useRangeQuery } from '../useRangeQuery'
import ChartPanel from '../components/ChartPanel.vue'
import DishDrawer from '../components/DishDrawer.vue'

const initialTab = useRoute().query.tab
const tab = ref(initialTab === 'waste' || initialTab === 'reviews' ? initialTab : 'portfolio')
const { data, range, loading, loadAll } = useRangeQuery(
  fetchAnalysis, response => response.portfolio.range, { inheritRange: true },
)
const portfolio = computed(() => data.value?.portfolio)
const waste = computed(() => data.value?.waste)
const reviews = computed(() => data.value?.reviews)
const nutrition = computed(() => data.value?.nutrition)

const page = ref(1)
watch(data, () => { page.value = 1 })
const drawerVisible = ref(false)
const drawerDishId = ref<number | null>(null)

const pct = (v: number) => `${(v * 100).toFixed(1)}%`
const money = (v: number) => `¥${v.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}`

const QUADRANT_COLORS: Record<string, string> = {
  明星: '#67c23a',
  金牛: '#409eff',
  问题: '#e6a23c',
  瘦狗: '#f56c6c',
}
const SENTIMENT_LABELS: Record<string, string> = { pos: '正面', neu: '中性', neg: '负面' }

onMounted(loadAll)

const sort = ref<DishSort>({ prop: 'revenue', order: null })
const pagedDishes = computed(() => dishPage(portfolio.value?.dishes ?? [], sort.value, page.value, 10))

function sortDishes({ prop, order }: { prop: string | null; order: string | null }) {
  sort.value = { prop: prop === 'quantity' ? prop : 'revenue',
    order: order === 'ascending' || order === 'descending' ? order : null }
  page.value = 1
}

function openDrawer(dishId: number) {
  drawerDishId.value = dishId
  drawerVisible.value = true
}

const scatterOption = computed<EChartsOption>(() => {
  const pf = portfolio.value
  const series = Object.keys(QUADRANT_COLORS).map((q) => ({
    name: q,
    type: 'scatter' as const,
    itemStyle: { color: QUADRANT_COLORS[q] },
    symbolSize: (val: number[]) => Math.max(6, Math.sqrt(val[2]) / 8),
    data: (pf?.dishes ?? [])
      .filter((d) => d.quadrant === q)
      .map((d) => [d.quantity, +(d.margin_rate * 100).toFixed(2), d.revenue, d.name]),
  }))
  if (series.length && pf) {
    Object.assign(series[0], {
      markLine: {
        silent: true,
        lineStyle: { type: 'dashed', color: '#909399' },
        data: [{ xAxis: pf.thresholds.qty_median }, { yAxis: pf.thresholds.margin_median * 100 }],
      },
    })
  }
  return {
    tooltip: dishTooltip,
    legend: { data: Object.keys(QUADRANT_COLORS) },
    xAxis: { type: 'value', name: '销量' },
    yAxis: { type: 'value', name: '毛利率（%）' },
    series,
  }
})

const wasteTopOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 110 },
  xAxis: { type: 'value', name: '浪费量' },
  yAxis: { type: 'category', inverse: true, data: waste.value?.top_dishes.map((d) => d.name) ?? [] },
  series: [
    {
      type: 'bar',
      data: waste.value?.top_dishes.map((d) => d.wasted) ?? [],
      itemStyle: { color: '#e6a23c' },
      label: { show: true, position: 'right' },
    },
  ],
}))

function shareChart(items: { name: string; value: number }[], formatter?: string): EChartsOption {
  return {
    tooltip: { trigger: 'item', formatter },
    legend: { bottom: 0 },
    series: [{ type: 'pie', radius: ['35%', '65%'], data: items }],
  }
}

const reasonOption = computed(() => shareChart(
  waste.value?.by_reason.map(r => ({ name: r.reason, value: r.wasted })) ?? [],
))

const wasteTrendOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  legend: { data: ['备餐量', '浪费量'] },
  xAxis: { type: 'category', data: waste.value?.trend.map((t) => t.date) ?? [] },
  yAxis: { type: 'value' },
  series: [
    { name: '备餐量', type: 'line', data: waste.value?.trend.map((t) => t.prepared) ?? [] },
    { name: '浪费量', type: 'line', data: waste.value?.trend.map((t) => t.wasted) ?? [] },
  ],
}))

const ratingDistOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  xAxis: { type: 'category', data: ['1 星', '2 星', '3 星', '4 星', '5 星'] },
  yAxis: { type: 'value', name: '条数' },
  series: [
    {
      type: 'bar',
      itemStyle: { color: '#409eff' },
      data: [1, 2, 3, 4, 5].map((i) => reviews.value?.summary.rating_dist[String(i)] ?? 0),
      label: { show: true, position: 'top' },
    },
  ],
}))

const sentimentOption = computed(() => shareChart(
  Object.entries(reviews.value?.summary.sentiment_dist ?? {})
    .map(([key, value]) => ({ name: SENTIMENT_LABELS[key] ?? key, value })),
))

const tagOption = computed<EChartsOption>(() => {
  const entries = Object.entries(reviews.value?.summary.tag_counts ?? {}).slice(0, 10)
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 80 },
    xAxis: { type: 'value', name: '提及次数' },
    yAxis: { type: 'category', inverse: true, data: entries.map(([k]) => k) },
    series: [
      {
        type: 'bar',
        data: entries.map(([, v]) => v),
        itemStyle: { color: '#909399' },
        label: { show: true, position: 'right' },
      },
    ],
  }
})

const categoryOption = computed(() => shareChart(
  nutrition.value?.category_share.map(c => ({ name: c.category, value: c.revenue })) ?? [],
  '{b}：¥{c}（{d}%）',
))
</script>

<template>
  <div v-loading="loading">
    <el-card style="margin-bottom: 16px">
      <div style="display: flex; flex-wrap: wrap; gap: 10px; justify-content: space-between; align-items: center">
        <span style="font-weight: 600">菜品分析</span>
        <el-date-picker
          v-model="range"
          type="daterange"
          value-format="YYYY-MM-DD"
          :clearable="false"
          @change="loadAll"
        />
      </div>
    </el-card>

    <el-tabs v-model="tab" type="border-card">
      <el-tab-pane label="组合分析" name="portfolio">
        <el-alert
          v-if="portfolio?.slow_movers.length"
          type="warning"
          :closable="false"
          style="margin-bottom: 12px"
          :title="`滞销预警：${portfolio.slow_movers.length} 个菜品连续 7 天日销量低于档口均值的 20%`"
        >
          <div v-for="s in portfolio.slow_movers" :key="s.dish_id" style="font-size: 12px">
            {{ s.name }}（{{ s.stall_name }}）：日均 {{ s.avg_daily_qty }}，阈值 {{ s.threshold_qty }}
          </div>
        </el-alert>
        <el-alert
          v-else-if="portfolio"
          type="success"
          :closable="false"
          title="当前区间无滞销菜品"
          style="margin-bottom: 12px"
        />
        <el-card style="margin-bottom: 12px">
          <div style="font-weight: 600; margin-bottom: 8px">
            销量 × 毛利率四象限（虚线为中位数，点击表格行看单品详情）
          </div>
          <ChartPanel :option="scatterOption" height="360px" />
        </el-card>
        <el-table :data="pagedDishes" size="small" @row-click="(row: DishStat) => openDrawer(row.dish_id)" @sort-change="sortDishes">
          <el-table-column prop="name" label="菜品" width="130">
            <template #default="{ row }">
              <button type="button" class="dish-link" @click.stop="openDrawer(row.dish_id)">{{ row.name }}</button>
            </template>
          </el-table-column>
          <el-table-column prop="stall_name" label="档口" width="100" />
          <el-table-column prop="category" label="品类" width="70" />
          <el-table-column prop="quantity" label="销量" width="80" sortable="custom" />
          <el-table-column label="营收" width="110" sortable="custom" prop="revenue">
            <template #default="{ row }">{{ money(row.revenue) }}</template>
          </el-table-column>
          <el-table-column label="毛利率" width="90">
            <template #default="{ row }">{{ pct(row.margin_rate) }}</template>
          </el-table-column>
          <el-table-column label="象限" width="80">
            <template #default="{ row }">
              <el-tag :color="QUADRANT_COLORS[row.quadrant]" style="color: #fff" size="small">
                {{ row.quadrant }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="ABC" width="70">
            <template #default="{ row }">
              <el-tag :type="row.abc === 'A' ? 'danger' : row.abc === 'B' ? 'warning' : 'info'" size="small">
                {{ row.abc }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="评分" width="70">
            <template #default="{ row }">{{ row.avg_rating ?? '-' }}</template>
          </el-table-column>
          <el-table-column label="浪费率" width="90">
            <template #default="{ row }">{{ pct(row.waste_rate) }}</template>
          </el-table-column>
        </el-table>
        <el-pagination
          :pager-count="5"
          v-model:current-page="page"
          :page-size="10"
          :total="portfolio?.dishes.length ?? 0"
          layout="prev, pager, next, total"
          style="margin-top: 12px; justify-content: flex-end"
        />
      </el-tab-pane>

      <el-tab-pane label="浪费分析" name="waste">
        <el-row :gutter="12" style="margin-bottom: 12px">
          <el-col :span="8">
            <el-card>备餐量：{{ waste?.totals.prepared.toLocaleString() }}</el-card>
          </el-col>
          <el-col :span="8">
            <el-card>浪费量：{{ waste?.totals.wasted.toLocaleString() }}</el-card>
          </el-col>
          <el-col :span="8">
            <el-card>浪费率：{{ waste ? pct(waste.totals.rate) : '-' }}</el-card>
          </el-col>
        </el-row>
        <el-alert
          v-if="waste?.alerts.length"
          type="error"
          :closable="false"
          style="margin-bottom: 12px"
          :title="`浪费预警：${waste.alerts.length} 个菜品浪费率超 15% 且备餐量 ≥ 50`"
        >
          <div v-for="a in waste.alerts" :key="a.dish_id" style="font-size: 12px">
            {{ a.name }}（{{ a.stall_name }}）：浪费 {{ a.wasted }} / 备餐 {{ a.prepared }}（{{ pct(a.waste_rate) }}）
          </div>
        </el-alert>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-card><div class="chart-title">浪费量 Top 10</div><ChartPanel :option="wasteTopOption" /></el-card>
          </el-col>
          <el-col :span="12">
            <el-card><div class="chart-title">浪费原因构成</div><ChartPanel :option="reasonOption" /></el-card>
          </el-col>
        </el-row>
        <el-card style="margin-top: 12px">
          <div class="chart-title">备餐与浪费趋势</div>
          <ChartPanel :option="wasteTrendOption" />
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="评价分析" name="reviews">
        <el-row :gutter="12" style="margin-bottom: 12px">
          <el-col :span="12">
            <el-card>评价数：{{ reviews?.summary.count.toLocaleString() }}</el-card>
          </el-col>
          <el-col :span="12">
            <el-card>平均评分：{{ reviews?.summary.avg_rating ?? '-' }}</el-card>
          </el-col>
        </el-row>
        <el-row :gutter="12" style="margin-bottom: 12px">
          <el-col :span="8">
            <el-card><div class="chart-title">评分分布</div><ChartPanel :option="ratingDistOption" /></el-card>
          </el-col>
          <el-col :span="8">
            <el-card><div class="chart-title">情感构成</div><ChartPanel :option="sentimentOption" /></el-card>
          </el-col>
          <el-col :span="8">
            <el-card><div class="chart-title">标签 Top 10</div><ChartPanel :option="tagOption" /></el-card>
          </el-col>
        </el-row>
        <el-card>
          <div class="chart-title">最新负面评价</div>
          <el-table :data="reviews?.negative_recent ?? []" size="small">
            <el-table-column prop="dish_name" label="菜品" width="130" />
            <el-table-column prop="rating" label="评分" width="70" />
            <el-table-column prop="content" label="内容" />
            <el-table-column prop="created_at" label="时间" width="170" />
          </el-table>
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="营养结构" name="nutrition">
        <el-row :gutter="12" style="margin-bottom: 12px">
          <el-col :span="6">
            <el-card>平均热量：{{ nutrition?.summary.avg_calories ?? '-' }} kcal</el-card>
          </el-col>
          <el-col :span="6">
            <el-card>蛋白质：{{ nutrition?.summary.avg_protein_g ?? '-' }} g</el-card>
          </el-col>
          <el-col :span="6">
            <el-card>脂肪：{{ nutrition?.summary.avg_fat_g ?? '-' }} g</el-card>
          </el-col>
          <el-col :span="6">
            <el-card>碳水：{{ nutrition?.summary.avg_carbs_g ?? '-' }} g</el-card>
          </el-col>
        </el-row>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-card>
              <div class="chart-title">品类营收构成</div>
              <ChartPanel :option="categoryOption" />
            </el-card>
          </el-col>
          <el-col :span="12">
            <el-card>
              <div class="chart-title">轻食营收占比</div>
              <el-progress
                :percentage="+(((nutrition?.light_share ?? 0) * 100).toFixed(1))"
                :stroke-width="18"
                style="margin: 24px 0"
              />
              <p style="color: #909399; font-size: 12px">
                营养数值为按食材估算的模拟值，按销量加权；轻食占比反映健康餐品的经营比重。
              </p>
            </el-card>
          </el-col>
        </el-row>
      </el-tab-pane>
    </el-tabs>

    <DishDrawer
      v-model="drawerVisible"
      :dish-id="drawerDishId"
      :start="portfolio?.range.start ?? ''"
      :end="portfolio?.range.end ?? ''"
    />
  </div>
</template>

<style scoped>
.dish-link {
  border: none;
  background: transparent;
  color: var(--accent);
  padding: 0;
  text-align: left;
  cursor: pointer;
  font: inherit;
}
.dish-link:hover { text-decoration: underline; }
</style>
