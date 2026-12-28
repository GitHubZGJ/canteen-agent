import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { ElLoading } from 'element-plus'
import 'element-plus/dist/index.css'
import App from './App.vue'
import router from './router'
import { discardLegacyLogin, listenForSessionChanges, restoreSession } from './stores/session'

const desktop = import.meta.env.MODE === 'desktop'

async function start() {
  // 升级时不再信任旧版存储的身份。禁用浏览器存储时仍能使用内存会话。
  try { discardLegacyLogin(localStorage) } catch { /* 存储不可用 */ }
  if (desktop) {
    const { connect } = await import('./desktop/connection')
    await connect()
  } else {
    listenForSessionChanges(() => location.reload())
    await restoreSession()
  }
  createApp(App).use(createPinia()).use(router).use(ElLoading).mount('#app')
}

start().catch(() => {
  const root = document.getElementById('app')!
  root.textContent = desktop ? '无法连接本机工作区。' : '无法确认登录状态，请检查网络后重试。'
  const retry = document.createElement('button')
  retry.textContent = '重新连接'
  retry.onclick = () => location.reload()
  root.append(retry)
})
