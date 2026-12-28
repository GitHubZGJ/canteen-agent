<script setup lang="ts">
import { ElDrawer, ElDropdown, ElDropdownItem, ElDropdownMenu, ElIcon, ElMain, ElMessage } from 'element-plus'
import { ArrowDown, Expand } from '@element-plus/icons-vue'
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import WorkNav from './WorkNav.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const drawer = ref(false)
const roles: Record<string, string> = { admin: '管理员', manager: '经理', viewer: '只读用户' }
const title = computed(() => (route.meta.title as string) || '校园食堂智能体')

const signingOut = ref(false)
async function onLogout() {
  if (signingOut.value) return
  signingOut.value = true
  try {
    await auth.logout()
    await router.replace('/login')
  } catch {
    ElMessage.warning('未能确认退出，请检查网络后重试。')
  } finally {
    signingOut.value = false
  }
}
</script>

<template>
  <div class="workspace">
    <aside><WorkNav /></aside>
    <el-drawer v-model="drawer" direction="ltr" destroy-on-close :with-header="false" size="min(260px, 86vw)"
      class="nav-panel" title="业务导航">
      <WorkNav @select="drawer = false" />
    </el-drawer>
    <div class="workspace-body">
      <header class="app-bar">
        <button type="button" class="open-nav" aria-label="打开导航" :aria-expanded="drawer" @click="drawer = true">
          <el-icon><Expand /></el-icon>
        </button>
        <h1>{{ title }}</h1>
        <el-dropdown @command="onLogout">
          <button type="button" class="user-menu" aria-label="账户菜单" :disabled="signingOut">
            <span>{{ auth.user?.username }}</span>
            <span class="role">{{ roles[auth.user?.role || ''] || auth.user?.role }}</span>
            <el-icon><ArrowDown /></el-icon>
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="logout">退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </header>
      <el-main :key="route.path"><router-view /></el-main>
    </div>
  </div>
</template>

<style scoped>
.workspace {
  height: 100vh;
  height: 100dvh;
  display: grid;
  grid-template-columns: 194px minmax(0, 1fr);
  --nav-color: #12373d;
}
aside, :deep(.nav-panel) {
  background: var(--nav-color);
  overflow-y: auto;
}
:deep(.nav-panel .el-drawer__body) { padding: 0; }
.workspace-body {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}
.app-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  background: white;
  border-bottom: 1px solid var(--line);
  min-height: 58px;
  padding: 0 24px;
}
h1 {
  margin: 0 auto 0 0;
  font-size: 18px;
  font-weight: 650;
}
button {
  border: 0;
  padding: 5px 0;
  font: inherit;
  background: transparent;
  color: inherit;
  cursor: pointer;
  align-items: center;
  gap: 10px;
}
.user-menu { display: flex; color: var(--ink); }
.user-menu span:first-child { max-width: 28vw; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.role { font-size: 13px; color: var(--muted); }
.open-nav { display: none; font-size: 21px; }
.el-main { padding: 18px 24px 24px; }
@media (max-width: 960px) {
  .workspace { grid-template-columns: minmax(0, 1fr); }
  aside { display: none; }
  .open-nav { display: flex; }
  .el-main { padding: 12px; }
  .app-bar { min-height: 52px; padding: 0 16px; }
}
</style>
