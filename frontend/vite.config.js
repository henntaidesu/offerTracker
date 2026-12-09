import { fileURLToPath } from 'node:url'
import { defineConfig, searchForWorkspaceRoot } from 'vite'
import vue from '@vitejs/plugin-vue'

const WEB_PORT = Number(process.env.WEB_PORT || 10010)
const API_PORT = Number(process.env.API_PORT || 10011)
// the 使用手册 page shows docs/getting-started.*.md and its screenshots, which live outside the frontend folder
const DOCS = fileURLToPath(new URL('../docs', import.meta.url))

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '0.0.0.0',
    port: WEB_PORT,
    strictPort: true,
    proxy: { '/api': `http://127.0.0.1:${API_PORT}` },
    fs: { allow: [searchForWorkspaceRoot(process.cwd()), DOCS] },
  },
  preview: {
    host: '0.0.0.0',
  },
})
