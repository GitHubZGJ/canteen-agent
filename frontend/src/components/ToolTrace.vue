<script setup lang="ts">
import { ElTag } from 'element-plus'
import type { ToolCallInfo } from '../api/types'

defineProps<{ calls: ToolCallInfo[] }>()
const toolNames: Record<string, string> = {
  query_metrics: '查询经营指标', analyze_portfolio: '分析菜品组合',
  forecast_demand: '查看备餐预测', optimize_menu: '计算菜单优化方案',
  analyze_reviews: '汇总顾客评价', detect_waste: '检查浪费预警',
  create_suggestion: '创建建议草稿', generate_report: '生成经营周报',
}
</script>

<template>
  <details v-for="(t, ti) in calls" :key="ti" class="tool-card" data-testid="agent-tool">
    <summary>
      <strong>{{ toolNames[t.tool] || t.tool }}</strong>
      <el-tag :type="t.status === 'ok' ? 'success' : t.status === 'running' ? 'info' : 'danger'" size="small">
        {{ t.status === 'running' ? '调用中' : t.status === 'ok' ? '成功' : t.status === 'unknown' ? '结果待核对' : '失败' }}
      </el-tag>
      <span v-if="t.status === 'ok' || t.status === 'error'">{{ t.latency_ms || '<1' }} ms</span>
    </summary>
    <div>工具 <code>{{ t.tool }}</code></div>
    <div>参数 <code>{{ JSON.stringify(t.args) }}</code></div>
    <div v-if="t.summary">结果摘要 <code>{{ t.summary }}</code></div>
  </details>
</template>

<style scoped>
.tool-card summary { cursor: pointer; color: var(--muted); font-size: 12px; }
.tool-card strong { color: var(--ink); font-weight: 600; margin: 0 10px 0 4px; font-size: 13px; }
.tool-card summary > span:last-child { margin-left: 8px; }
.tool-card > div { font-size: 12px; margin-top: 6px; color: var(--muted); }
.tool-card code { color: var(--ink); white-space: pre-wrap; }
.tool-card {
  background: #f7fbfa;
  border: 1px solid #d8e8e5;
  border-radius: 6px;
  padding: 8px 10px;
  margin-bottom: 8px;
  max-width: 82%;
  overflow-wrap: anywhere;
}
@media (max-width: 760px) { .tool-card { max-width: 100%; } }
</style>
