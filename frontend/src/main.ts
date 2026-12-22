import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { ElLoading } from 'element-plus'
import 'element-plus/dist/index.css'
import App from './App.vue'
import router from './router'

function mount() {
  createApp(App).use(createPinia()).use(router).use(ElLoading).mount('#app')
}

if (import.meta.env.MODE === 'desktop') {
  import('./desktop/connection').then(m => m.connect()).then(mount).catch(() => {
    const root = document.getElementById('app')!
    root.textContent = '无法连接本机工作区。'
    const retry = document.createElement('button')
    retry.textContent = '重新连接'
    retry.onclick = () => location.reload()
    root.append(retry)
  })
} else {
  mount()
}

// 跨标签页切换账户后，不让旧页面继续展示上一位用户的数据或使用新令牌写入。
window.addEventListener('storage', event => {
  if (event.storageArea === localStorage && (event.key === null || event.key === 'token')) {
    window.location.reload()
  }
})
