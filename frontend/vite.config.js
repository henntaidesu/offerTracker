import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const WEB_PORT = Number(process.env.WEB_PORT || 10010)
const API_PORT = Number(process.env.API_PORT || 10011)

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '0.0.0.0',
    port: WEB_PORT,
    strictPort: true,
    proxy: { '/api': `http://127.0.0.1:${API_PORT}` },
  },
  preview: {
    host: '0.0.0.0',
  },
})
