<script setup lang="ts">
import { useHistory } from '../useHistory'
import {
  ElButton, ElCard, ElEmpty, ElMessage, ElOption, ElSelect,
} from 'element-plus'
import { computed, ref } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import { fetchReport, fetchReports, generateWeekly } from '../api/reports'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const canManage = computed(() => ['admin', 'manager'].includes(auth.user?.role || ''))

const { rows: reports, detail, loading, saving: generating, open: openReport, save } =
  useHistory(fetchReports, fetchReport)
const days = ref(7)

const html = computed(() =>
  detail.value ? DOMPurify.sanitize(marked.parse(detail.value.content_md, { async: false }), {
    ALLOWED_TAGS: ['h1', 'h2', 'h3', 'p', 'table', 'thead', 'tbody', 'th', 'tr', 'td',
      'ul', 'ol', 'li', 'strong', 'em', 'code', 'br', 'blockquote'],
    ALLOWED_ATTR: [],
    ALLOW_DATA_ATTR: false,
    ALLOW_ARIA_ATTR: false,
  }) : '',
)

async function generate() {
  if (await save(() => generateWeekly({ days: days.value }))) ElMessage.success('周报已生成')
}

function exportMarkdown() {
  if (!detail.value) return
  const blob = new Blob([detail.value.content_md], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `食堂经营周报-${detail.value.period}.md`
  link.click()
  URL.revokeObjectURL(url)
}

</script>

<template>
  <div v-loading="loading" class="reports">
    <el-card class="report-list" body-style="padding: 0">
      <div style="padding: 12px; border-bottom: 1px solid #eee">
        <div style="display: flex; gap: 8px">
          <el-select v-model="days" style="width: 110px">
            <el-option v-for="d in [7, 14, 30]" :key="d" :label="`近 ${d} 天`" :value="d" />
          </el-select>
          <el-button type="primary" :loading="generating" :disabled="!canManage" @click="generate">
            生成周报
          </el-button>
        </div>
        <div v-if="!canManage" style="color: #909399; font-size: 12px; margin-top: 8px">
          只读角色不能生成报告
        </div>
      </div>
      <div class="report-rows">
        <div
          v-for="r in reports"
          :key="r.id"
          role="button"
          tabindex="0"
          class="history-entry"
          :aria-pressed="detail?.id === r.id"
          @keydown.enter.prevent="openReport(r)"
          @keydown.space.prevent="openReport(r)"
          @click="openReport(r)"
        >
          <div style="font-size: 13px; font-weight: 600">#{{ r.id }} {{ r.period }}</div>
          <div style="font-size: 12px; color: var(--muted); margin-top: 2px">{{ r.created_at.slice(0, 16) }}</div>
        </div>
        <div v-if="!reports.length" style="color: #c0c4cc; font-size: 12px; text-align: center; padding: 20px 0">
          暂无报告，点击上方生成
        </div>
      </div>
    </el-card>

    <el-card style="flex: 1; min-width: 0">
      <template v-if="detail">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px">
          <div>
            <span style="font-weight: 600">周报 #{{ detail.id }}</span>
            <span style="color: #909399; font-size: 12px; margin-left: 8px">{{ detail.period }}</span>
          </div>
          <el-button size="small" @click="exportMarkdown">导出 Markdown</el-button>
        </div>
        <div class="markdown-body" data-testid="report-content" v-html="html" />
      </template>
      <el-empty v-else description="选择或生成一份周报" />
    </el-card>
  </div>
</template>

<style scoped>
.reports { display: flex; gap: 12px; align-items: flex-start; }
.report-list { width: 260px; flex-shrink: 0; }
.report-rows { max-height: calc(100vh - 240px); overflow-y: auto; }
.markdown-body { overflow-wrap: anywhere; }
@media (max-width: 760px) {
  .reports { flex-direction: column; align-items: stretch; }
  .report-list { width: auto; }
  .report-rows { display: flex; overflow-x: auto; }
  .history-entry { min-width: 205px; }
}
.markdown-body {
  line-height: 1.8;
  font-size: 14px;
  color: #303133;
}
.markdown-body :deep(h1) {
  font-size: 22px;
  border-bottom: 1px solid #eee;
  padding-bottom: 8px;
}
.markdown-body :deep(h2) {
  font-size: 17px;
  margin-top: 20px;
}
.markdown-body :deep(table) {
  border-collapse: collapse;
  width: 100%;
  margin: 8px 0;
}
.markdown-body :deep(th),
.markdown-body :deep(td) {
  border: 1px solid #ebeef5;
  padding: 6px 10px;
  text-align: left;
}
.markdown-body :deep(th) {
  background: #f5f7fa;
}
.markdown-body :deep(blockquote) {
  margin: 12px 0;
  padding: 8px 12px;
  background: #f5f7fa;
  border-left: 3px solid #dcdfe6;
  color: #909399;
}
</style>
