<script lang="ts">
import { HeatmapChart } from 'echarts/charts'
import { VisualMapContinuousComponent } from 'echarts/components'
import { use } from 'echarts/core'

use([HeatmapChart, VisualMapContinuousComponent])
</script>

<script setup lang="ts">
import {
  ElButton, ElDatePicker,
} from 'element-plus'
import { computed, onMounted } from 'vue'
import type { EChartsOption } from 'echarts'
import { fetchDashboard, type Dashboard } from '../api/dashboard'
import { changeColor } from '../analysisDisplay'
import { useRangeQuery } from '../useRangeQuery'
import ChartPanel from '../components/ChartPanel.vue'

const props = defineProps<{ initialDashboard?: Promise<Dashboard | null> }>()
const { data, range, loading, loadAll } = useRangeQuery(
  fetchDashboard, response => response.overview.range, { initial: props.initialDashboard },
)
const overview = computed(() => data.value?.overview)
const trend = computed(() => data.value?.trend ?? [])
const ranking = computed(() => data.value?.ranking ?? [])
const heatmap = computed(() => data.value?.heatmap)
const chartHeight = 'clamp(214px, calc((100dvh - 408px) / 2), 330px)'

const money = (v: number | null) =>
  v === null ? '-' : `¥${v.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}`
const pct = (v: number | null) => (v === null ? '-' : `${(v * 100).toFixed(1)}%`)
const int = (v: number | null) => (v === null ? '-' : v.toLocaleString('zh-CN'))
const score = (v: number | null) => (v === null ? '-' : v.toFixed(2))

const kpiDefs = [
  { key: 'revenue', label: '营收', fmt: money, invert: false },
  { key: 'orders', label: '订单数', fmt: int, invert: false },
  { key: 'avg_value', label: '客单价', fmt: money, invert: false },
  { key: 'gross_margin', label: '毛利率', fmt: pct, invert: false },
  { key: 'waste_rate', label: '浪费率', fmt: pct, invert: true },
  { key: 'satisfaction', label: '满意度', fmt: score, invert: false },
]

function deltaText(delta: number | null) {
  if (delta === null) return '环比 -'
  const value = delta * 100
  if (Math.abs(value) < 0.05) return '环比 0.0%'
  return `环比 ${value >= 0 ? '+' : ''}${value.toFixed(1)}%`
}

function deltaColor(delta: number | null, invert: boolean) {
  return changeColor(delta !== null && Math.abs(delta * 100) >= 0.05 ? delta : null, invert)
}

onMounted(loadAll)

const trendOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  legend: { data: ['营收', '订单数'], top: 3, right: 0 },
  grid: { left: 58, right: 46, top: 55, bottom: 24 },
  xAxis: { type: 'category', boundaryGap: false, axisLabel: { formatter: (day: string) => day.slice(5) },
    data: trend.value.map(t => t.date) },
  yAxis: [
    { type: 'value', name: '营收（元）' },
    { type: 'value', name: '订单数', splitLine: { show: false } },
  ],
  series: [
    {
      name: '营收',
      type: 'line',
      showSymbol: false,
      lineStyle: { width: 2.5 },
      areaStyle: { opacity: 0.1 },
      data: trend.value.map((t) => t.revenue),
    },
    { name: '订单数', type: 'line', showSymbol: false, lineStyle: { type: 'dashed' }, yAxisIndex: 1, data: trend.value.map((t) => t.orders) },
  ],
}))

const slotsOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 58, right: 14, top: 40, bottom: 24 },
  xAxis: { type: 'category', data: overview.value?.slots.map((s) => s.label) ?? [] },
  yAxis: { type: 'value', name: '订单数' },
  series: [
    {
      type: 'bar',
      data: overview.value?.slots.map((s) => s.orders) ?? [],
      label: { show: true, position: 'top' },
      barMaxWidth: 48,
      itemStyle: { color: '#24897e', borderRadius: [4, 4, 0, 0] },
    },
  ],
}))

const rankingOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 84, right: 80, top: 10, bottom: 23 },
  xAxis: { type: 'value', splitNumber: 3, axisLabel: { hideOverlap: true } },
  yAxis: { type: 'category', inverse: true, axisLabel: { width: 75, overflow: 'truncate' }, data: ranking.value.map((r) => r.name) },
  series: [
    {
      type: 'bar',
      data: ranking.value.map((r) => r.revenue),
      label: { show: true, position: 'right' },
      barMaxWidth: 14,
      itemStyle: { color: '#3b7790', borderRadius: [0, 3, 3, 0] },
    },
  ],
}))

const heatmapOption = computed<EChartsOption>(() => {
  const h = heatmap.value
  const max = h && h.data.length ? Math.max(...h.data.map((d) => d[2])) : 1
  return {
    tooltip: { position: 'top' },
    grid: { top: 12, left: 40, right: 8, bottom: 58 },
    xAxis: { type: 'category', data: (h?.hours ?? []).map((x) => `${x}:00`) },
    yAxis: { type: 'category', inverse: true, axisLabel: { interval: 0 }, data: h?.days ?? [] },
    visualMap: {
      min: 0,
      max,
      orient: 'horizontal',
      left: 'center',
      bottom: 0,
      inRange: { color: ['#edf6f4', '#b9e1d9', '#66baac', '#198577', '#085047'] },
    },
    series: [{ type: 'heatmap', data: h?.data ?? [], itemStyle: { borderColor: '#fff', borderWidth: 2 }, label: { show: (h?.hours.length ?? 0) <= 9 } }],
  }
})
</script>

<template>
  <div v-loading="loading && !!overview" class="dashboard" :aria-busy="loading">
    <div class="scope">
      <div>
        <h2>经营概览</h2>
        <span role="status">{{ loading ? '正在读取经营数据…' : '环比按上一等长周期计算' }}</span>
      </div>
      <el-date-picker
        v-model="range"
        type="daterange"
        value-format="YYYY-MM-DD"
        start-placeholder="开始日期"
        end-placeholder="结束日期"
        range-separator="至"
        :clearable="false"
        @change="loadAll"
      />
    </div>
    <section v-if="!overview && !loading" class="no-data">
      <h2>暂时无法显示经营数据</h2>
      <p>可在数据管理中确认订单已导入，或重新选择日期。</p>
      <el-button @click="loadAll">重新加载</el-button>
      <router-link to="/data">查看数据管理</router-link>
    </section>
    <template v-else>
      <dl class="indicators">
        <div v-for="def in kpiDefs" :key="def.key">
          <dt>{{ def.label }}</dt>
          <dd data-testid="kpi-value">{{ def.fmt(overview?.kpis[def.key]?.value ?? null) }}</dd>
          <dd v-if="overview" class="change" :style="{ color: deltaColor(overview.kpis[def.key].delta, def.invert) }">
            {{ deltaText(overview.kpis[def.key].delta) }}
          </dd>
        </div>
      </dl>

      <div v-if="overview" class="plots">
        <section>
          <h2>营收与订单趋势</h2>
          <ChartPanel instant :option="trendOption" :height="chartHeight" />
        </section>
        <section>
          <h2>各餐段订单量</h2>
          <ChartPanel instant :option="slotsOption" :height="chartHeight" />
        </section>
        <section>
          <h2>档口营收排行 <small>元</small></h2>
          <ChartPanel instant :option="rankingOption" :height="chartHeight" />
        </section>
        <section>
          <h2>就餐时段热力图 <small>订单数</small></h2>
          <ChartPanel instant :option="heatmapOption" :height="chartHeight" />
        </section>
      </div>
    </template>
  </div>
</template>

<style scoped>
.dashboard { --gap: 14px; display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--gap); }
.scope, .scope > div { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.scope { justify-content: space-between; }
.scope :deep(.el-date-editor.el-range-editor) { flex: 0 1 300px; min-width: 0; }
.scope span, small, dt { font-size: 13px; font-weight: 400; color: var(--muted); }
h2 { margin: 0; font-size: 16px; font-weight: 620; }
small { margin-left: 6px; }
.indicators, section { background: white; border: 1px solid var(--line); border-radius: 10px; }
.indicators { display: grid; grid-template-columns: 1.17fr repeat(5, minmax(0, 1fr)); margin: 0; padding: 15px 0; }
.indicators > div { min-width: 0; padding: 0 clamp(12px, 1.4vw, 24px); }
.indicators > div + div { border-left: 1px solid var(--line); }
dd { margin: 1px 0; font-size: clamp(19px, 1.75vw, 28px); font-weight: 640; letter-spacing: -.025em; overflow-wrap: anywhere; }
.change { font-size: 12px; font-weight: 500; letter-spacing: 0; }
.plots { display: grid; gap: var(--gap); grid-template-columns: repeat(12, minmax(0, 1fr)); }
.plots section { min-width: 0; padding: 14px 16px 10px; grid-column: span 5; }
.plots section:first-child, .plots section:last-child { grid-column: span 7; }
.no-data { padding: 48px 16px; text-align: center; color: var(--muted); }
.no-data a { margin-left: 18px; color: var(--accent); }
@media (max-width: 1170px) {
  .indicators { grid-template-columns: repeat(3, minmax(0, 1fr)); row-gap: 16px; }
  .indicators > div:nth-child(4) { border-left: 0; }
}
@media (max-width: 850px) {
  .plots { display: flex; flex-direction: column; }
  .plots section { padding: 12px; }
}
@media (max-width: 620px) {
  .dashboard { --gap: 10px; }
  .scope { gap: 8px; }
  .scope :deep(.el-date-editor.el-range-editor) { flex-basis: 100%; }
  .indicators { grid-template-columns: repeat(2, minmax(0, 1fr)); row-gap: 12px; }
  .indicators > div:nth-child(odd) { border-left: 0; }
  .indicators > div:nth-child(even) { border-left: 1px solid var(--line); }
}
</style>
