<script setup lang="ts">
import { ElIcon, ElMenu, ElMenuItem } from 'element-plus'
import { useRoute } from 'vue-router'
import { ChatDotRound, DataLine, Dish, Document, Files, MagicStick, Tickets, TrendCharts } from '@element-plus/icons-vue'

const route = useRoute()
const emit = defineEmits<{ select: [] }>()
const items = [
  { path: '/dashboard', label: '经营大屏', icon: DataLine },
  { path: '/dishes', label: '菜品分析', icon: Dish },
  { path: '/forecast', label: '预测备餐', icon: TrendCharts },
  { path: '/optimization', label: '菜单优化', icon: MagicStick },
  { path: '/agent', label: '智能助手', icon: ChatDotRound },
  { path: '/suggestions', label: '建议工单', icon: Tickets },
  { path: '/reports', label: '报告中心', icon: Document },
  { path: '/data', label: '数据管理', icon: Files },
]
</script>

<template>
  <nav class="work-nav" aria-label="业务导航">
    <div class="brand">食堂智能体</div>
    <el-menu :default-active="route.path" router @select="emit('select')">
      <el-menu-item v-for="item in items" :key="item.path" :index="item.path">
        <el-icon><component :is="item.icon" /></el-icon>
        <span>{{ item.label }}</span>
      </el-menu-item>
    </el-menu>
  </nav>
</template>

<style scoped>
.work-nav {
  padding: 0 12px 24px;
  color: #fff;
}
.brand {
  display: flex;
  align-items: center;
  height: 76px;
  padding-left: 17px;
  font-size: 20px;
  font-weight: 650;
  letter-spacing: .05em;
}
.el-menu {
  --el-menu-bg-color: transparent;
  --el-menu-text-color: #c1d3d4;
  --el-menu-active-color: white;
  --el-menu-hover-bg-color: #214b50;
  --el-menu-item-height: 46px;
  --el-menu-base-level-padding: 16px;
  border: none;
}
.el-menu-item {
  margin-bottom: 4px;
  font-size: 15px;
  border-radius: 7px;
  gap: 6px;
}
.el-menu-item.is-active {
  background: #20645e;
  font-weight: 600;
}
.el-menu-item:focus-visible {
  outline: 2px solid #7be0cc;
  outline-offset: -2px;
}
</style>
