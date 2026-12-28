import { createRouter, createWebHistory } from 'vue-router'
import { fetchDashboard } from '../api/dashboard'
import { useAuthStore } from '../stores/auth'
const desktop = import.meta.env.MODE === 'desktop'
const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: () => import('../views/LoginView.vue') },
    {
      path: '/',
      component: desktop ? () => import('../desktop/DeskShell.vue') : () => import('../layouts/MainLayout.vue'),
      redirect: desktop ? '/agent' : '/dashboard',
      children: [
        {
          path: 'dashboard',
          component: () => import('../views/DashboardView.vue'),
          props: route => ({ initialDashboard: route.meta.initialDashboard }),
          meta: { title: '经营大屏' },
        },
        {
          path: 'dishes',
          component: () => import('../views/DishesView.vue'),
          meta: { title: '菜品分析' },
        },
        {
          path: 'forecast',
          component: () => import('../views/ForecastView.vue'),
          meta: { title: '预测备餐' },
        },
        {
          path: 'optimization',
          component: () => import('../views/OptimizationView.vue'),
          meta: { title: '菜单优化' },
        },
        {
          path: 'agent',
          component: desktop ? () => import('../desktop/DeskChat.vue') : () => import('../views/AgentView.vue'),
          meta: { title: '智能助手' },
        },
        {
          path: 'suggestions',
          component: () => import('../views/SuggestionsView.vue'),
          meta: { title: '建议工单' },
        },
        {
          path: 'reports',
          component: () => import('../views/ReportsView.vue'),
          meta: { title: '报告中心' },
        },
        {
          path: 'data',
          component: () => import('../views/DataView.vue'),
          meta: { title: '数据管理' },
        },
      ],
    },
  ],
})

router.beforeEach((to, from) => {
  const auth = useAuthStore()
  if (to.path === '/login') return desktop ? '/agent' : auth.user ? '/dashboard' : undefined
  if (!auth.user) return '/login'
  if (to.path === '/dashboard' && from.path !== to.path) {
    // 与页面代码并行下载，仅供本次导航消费。HTTP 层已提示错误，页面保留重试入口。
    to.meta.initialDashboard = fetchDashboard().catch(() => null)
  }
})

export default router
