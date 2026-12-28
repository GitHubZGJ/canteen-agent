import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig(({ mode }) => ({
  plugins: [vue()],
  build: {
    license: mode === 'desktop' ? { fileName: 'ThirdPartyLicenses.md' } : false,
    rolldownOptions: {
      output: {
        // 图表绘制引擎独立缓存，修改业务图表时不需要重新下载它。
        codeSplitting: { groups: [{ name: 'zrender', test: /node_modules[\\/]zrender[\\/]/ }] },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false },
    },
  },
}))
