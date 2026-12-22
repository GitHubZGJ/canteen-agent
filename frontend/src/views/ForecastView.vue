<script setup lang="ts">
import { useHistory } from '../useHistory'
import { useDishOptions } from '../useDishOptions'
import {
  ElButton, ElCard, ElCol, ElDatePicker, ElInputNumber, ElMessage, ElOption, ElRow, ElSelect, ElTable,
  ElTableColumn,
} from 'element-plus'
import { changeColor, errorReduction } from '../analysisDisplay'
import DishOptions from '../components/DishOptions.vue'
import { computed, ref, watch } from 'vue'
import type { EChartsOption } from 'echarts'
import ChartPanel from '../components/ChartPanel.vue'
import {
  createForecastRun,
  fetchForecastDetail,
  fetchForecastRuns,
} from '../api/runs'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const canRun = computed(() => ['admin', 'manager'].includes(auth.user?.role || ''))

const dishOptions = useDishOptions()
const dishId = ref<number | null>(null)
const horizon = ref(14)
const safety = ref(1.1)
const historyRange = ref<[string, string] | null>(null)
const { rows: history, detail, saving: running, open: openRun, save } =
  useHistory(fetchForecastRuns, fetchForecastDetail)
const seriesKey = ref('')

function currentDishName(id: number) {
  return dishOptions.value.find((d) => d.id === id)?.name ?? id
}

const SLOT_LABELS: Record<string, string> = { breakfast: '早餐', lunch: '午餐', dinner: '晚餐' }

const seriesOptions = computed(() =>
  (detail.value?.series ?? []).map((s) => ({
    value: `${s.dish_id}-${s.slot}`,
    label: `${s.dish_name} · ${SLOT_LABELS[s.slot] ?? s.slot}`,
  })),
)

const currentSeries = computed(() => {
  if (!detail.value?.series.length) return null
  if (!seriesKey.value) return detail.value.series[0]
  const [d, s] = seriesKey.value.split('-')
  return detail.value.series.find((x) => x.dish_id === Number(d) && x.slot === s) ?? null
})

watch(detail, (data) => {
  const first = data?.series[0]
  seriesKey.value = first ? `${first.dish_id}-${first.slot}` : ''
})

async function runNow() {
  const ok = await save(async () => {
    const [start, end] = historyRange.value ?? []
    const body = { horizon: horizon.value, safety_factor: safety.value, dish_id: dishId.value || null, start, end }
    const run = await createForecastRun(body)
    return fetchForecastDetail(run.run_id)
  })
  if (ok) ElMessage.success('回测完成')
}

const pct = (v: number | null | undefined) => (v == null ? '-' : `${(v * 100).toFixed(1)}%`)

const comparison = computed(() => {
  const p = detail.value?.params
  const hw = p?.holt_winters
  const nv = p?.seasonal_naive_same_subset
  if (!hw || !nv || hw.mae == null || nv.mae == null) return null
  return {
    hw,
    nv,
    improveMae: errorReduction(hw.mae, nv.mae),
  }
})

const prepRows = computed(() => {
  const rows = detail.value?.params.prep_suggestions ?? []
  return rows.slice().sort((a, b) => b.estimated_saving - a.estimated_saving).slice(0, 15)
})

const chartOption = computed<EChartsOption>(() => {
  const s = currentSeries.value
  return {
    tooltip: { trigger: 'axis' },
    legend: { data: ['实际', '预测', '上界', '下界'] },
    xAxis: { type: 'category', data: s?.points.map((p) => p.date) ?? [] },
    yAxis: { type: 'value', name: '销量（份）' },
    series: [
      { name: '实际', type: 'line', data: s?.points.map((p) => p.actual) ?? [] },
      {
        name: '预测',
        type: 'line',
        lineStyle: { type: 'dashed' },
        data: s?.points.map((p) => p.predicted) ?? [],
      },
      {
        name: '上界',
        type: 'line',
        symbol: 'none',
        lineStyle: { type: 'dotted', color: '#c0c4cc' },
        data: s?.points.map((p) => p.upper) ?? [],
      },
      {
        name: '下界',
        type: 'line',
        symbol: 'none',
        lineStyle: { type: 'dotted', color: '#c0c4cc' },
        data: s?.points.map((p) => p.lower) ?? [],
      },
    ],
  }
})
</script>

<template>
  <div>
    <el-card style="margin-bottom: 16px">
      <div style="display: flex; gap: 12px; align-items: center; flex-wrap: wrap">
        <el-select
          v-model="dishId"
          placeholder="全部菜品（默认）"
          clearable
          filterable
          style="width: 220px"
        >
          <DishOptions :dishes="dishOptions" />
        </el-select>
        <el-select v-model="horizon" style="width: 110px">
          <el-option v-for="h in [7, 14, 21, 28]" :key="h" :label="`${h} 天`" :value="h" />
        </el-select>
        <el-date-picker v-model="historyRange" type="daterange" value-format="YYYY-MM-DD"
          start-placeholder="历史开始日" end-placeholder="历史结束日" range-separator="至"
          :disabled="running" style="max-width: 275px; min-width: 230px" />
        <span>安全系数</span>
        <el-input-number v-model="safety" :min="1.0" :max="1.5" :step="0.05" style="width: 110px" />
        <el-button type="primary" :loading="running" :disabled="!canRun" @click="runNow">
          发起回测预测
        </el-button>
        <span v-if="!canRun" style="color: #909399; font-size: 12px">当前角色无发起权限</span>
      </div>
      <p class="range-note">默认使用全部历史。可选择最多 3,660 天，按区间内首末订单日期计算，至少需覆盖回测天数加 28 天。</p>
    </el-card>

    <el-row v-if="comparison" :gutter="12" style="margin-bottom: 16px">
      <el-col :span="5">
        <el-card>
          <div class="kpi-label">Holt-Winters MAE</div>
          <div class="kpi-value">{{ comparison.hw.mae }}</div>
        </el-card>
      </el-col>
      <el-col :span="5">
        <el-card>
          <div class="kpi-label">季节朴素基线 MAE</div>
          <div class="kpi-value">{{ comparison.nv.mae }}</div>
        </el-card>
      </el-col>
      <el-col :span="5">
        <el-card>
          <div class="kpi-label">MAE 改进</div>
          <div class="kpi-value" :style="{ color: changeColor(comparison.improveMae) }">
            {{ comparison.improveMae != null && comparison.improveMae > 0 ? '+' : '' }}{{ pct(comparison.improveMae) }}
          </div>
        </el-card>
      </el-col>
      <el-col :span="5">
        <el-card>
          <div class="kpi-label">MAPE 对比（HW / 基线）</div>
          <div class="kpi-value">{{ pct(comparison.hw.mape) }} / {{ pct(comparison.nv.mape) }}</div>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card>
          <div class="kpi-label">预计日节约</div>
          <div class="kpi-value" style="color: var(--accent)">
            {{ detail?.params.total_estimated_saving ?? '-' }} 份
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-card v-if="detail" style="margin-bottom: 16px">
      <div style="display: flex; flex-wrap: wrap; gap: 8px; justify-content: space-between; align-items: center; margin-bottom: 8px">
        <span style="font-weight: 600">
          回测 #{{ detail.id }} · {{ detail.target_start }} ～ {{ detail.target_end }}
          <br>
          <small v-if="detail.params.training_end">
            训练{{ detail.params.training_start ? '自 ' + detail.params.training_start + ' ' : '' }}截至 {{ detail.params.training_end }}，点线为训练期周波动参考带
          </small>
          <small v-else>历史回测口径，点线按测试期残差计算</small>
        </span>
        <span v-if="detail.archived">历史数据集，保留运行时的结果。</span>
        <span v-if="detail.missing_actual_points">有 {{ detail.missing_actual_points }} 个旧预测点未保存实际量，已留空。</span>
        <span v-if="detail.unassigned_points">已保留 {{ detail.unassigned_points }} 个缺少菜品归属的历史预测点。</span>
        <span v-if="detail.reconstructed_actual_points">
          此历史运行有 {{ detail.reconstructed_actual_points }} 个实际值按现有订单重算，可能与保存的误差指标不一致。
        </span>
        <el-select v-model="seriesKey" filterable style="width: 260px" placeholder="选择菜品与时段">
          <el-option
            v-for="opt in seriesOptions"
            :key="opt.value"
            :label="opt.label"
            :value="opt.value"
          />
        </el-select>
      </div>
      <ChartPanel v-if="currentSeries" :option="chartOption" height="clamp(240px, 34vh, 340px)" />
      <p v-else>没有可展示的餐段序列。</p>
    </el-card>

    <el-row :gutter="12">
      <el-col :span="12">
        <el-card>
          <div class="card-title">备餐建议（按预计节约排序）</div>
          <el-table v-if="prepRows.length" :data="prepRows" size="small" max-height="360">
            <el-table-column label="菜品" width="120">
              <template #default="{ row }">
                {{ detail?.params.catalog?.[row.dish_id]?.dish_name ?? currentDishName(row.dish_id) }}
              </template>
            </el-table-column>
            <el-table-column prop="avg_daily_forecast" label="日均预测" width="90" />
            <el-table-column prop="suggested_prep" label="建议备餐" width="90" />
            <el-table-column prop="hist_avg_wasted" label="历史均浪费" width="100" />
            <el-table-column prop="estimated_saving" label="预计节约" width="90" />
          </el-table>
          <p v-else style="color: #909399">发起一次预测后生成。</p>
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card>
          <div class="card-title">运行历史</div>
          <el-table :data="history" size="small" max-height="360" @row-click="openRun">
            <el-table-column prop="id" label="#" width="60" />
            <el-table-column label="范围" width="100">
              <template #default="{ row }">{{ row.dish_id ? `菜品 ${row.dish_id}` : '全部' }}</template>
            </el-table-column>
            <el-table-column prop="mae" label="MAE" width="80" />
            <el-table-column label="MAPE" width="90">
              <template #default="{ row }">{{ pct(row.mape) }}</template>
            </el-table-column>
            <el-table-column prop="target_end" label="回测截止" width="110" />
            <el-table-column prop="created_at" label="创建时间" />
          </el-table>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.range-note { font-size: 12px; line-height: 1.6; margin: 12px 0 0; color: var(--muted); }
</style>
