import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [vue(), tailwindcss()],
  build: {
    chunkSizeWarningLimit: 700,
  },
  server: {
    proxy: {
      // `uv run app --port N` passes the backend address here.
      '/api': process.env.LOOKBACK_API_URL ?? 'http://localhost:8765',
    },
  },
})
