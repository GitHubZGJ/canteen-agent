<script setup lang="ts">
import { ElConfigProvider } from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
</script>

<template>
  <el-config-provider :locale="zhCn"><router-view /></el-config-provider>
</template>

<style>
:root {
  --ink: #172f36;
  --muted: #536a72;
  --line: #dfe8e8;
  --accent: #096d64;
  --el-color-primary: var(--accent);
  --el-color-primary-dark-2: #07544d;
  --el-color-primary-light-3: #28887d;
  --el-color-primary-light-5: #59a79e;
  --el-color-primary-light-7: #b1d8d1;
  --el-color-primary-light-8: #cde7e3;
  --el-color-primary-light-9: #eaf6f3;
  --el-text-color-primary: var(--ink);
  --el-text-color-regular: #374e56;
  --el-text-color-secondary: var(--muted);
  --el-border-color-lighter: var(--line);
  --el-border-radius-base: 6px;
  --el-box-shadow-light: 0 1px 2px #12373d0a;
}
body {
  margin: 0;
  background: #f3f6f6;
  color: var(--ink);
  font: 14px/1.5 system-ui, "Microsoft YaHei", sans-serif;
  font-variant-numeric: tabular-nums;
}
button:focus-visible, [tabindex="0"]:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
.history-entry { padding: 10px 12px; cursor: pointer; border-left: 3px solid transparent; }
.history-entry:hover { background: #f2f8f7; }
.history-entry[aria-pressed="true"] { background: #e8f4f1; border-left-color: var(--accent); }
.el-main, .el-card, .el-col { min-width: 0; }
.el-card { --el-card-border-radius: 9px; --el-card-padding: 18px; }
.el-table { --el-table-header-bg-color: #f6f9f9; --el-table-header-text-color: #485f66; }
.el-table--small { font-size: 13px; }
.el-tabs--border-card { box-shadow: none; border-radius: 8px; }
.el-tabs__content, .el-tab-pane { min-width: 0; }
.el-card .el-date-editor.el-range-editor { flex: 0 1 310px; min-width: 0; }
.el-card .el-select { max-width: 100%; }
.el-drawer__header { margin-bottom: 0; color: var(--ink); }
.chart-title, .card-title { font-weight: 600; font-size: 15px; margin-bottom: 8px; }
.kpi-label { color: var(--muted); font-size: 13px; }
.kpi-value { font-size: 22px; font-weight: 600; margin-top: 6px; overflow-wrap: anywhere; }
@media (max-width: 760px) {
  .el-card { --el-card-padding: 14px; }
  .el-main .el-row { row-gap: 10px; }
  .el-main .el-col-12, .el-main .el-col-8, .el-main .el-col-16 {
    flex: 0 0 100%;
    max-width: 100%;
  }
  .el-main .el-col-6, .el-main .el-col-5, .el-main .el-col-4 {
    flex: 0 0 50%;
    max-width: 50%;
  }
  .el-overlay .el-drawer.rtl { width: min(98vw, 600px) !important; }
  .el-dialog { max-width: calc(100vw - 24px); }
  .el-drawer__body { padding: 12px; }
  .el-card .el-date-editor.el-range-editor { flex: 1 1 100%; }
  .el-pagination { flex-wrap: wrap; }
  .kpi-value { font-size: 19px; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
  }
}
</style>
