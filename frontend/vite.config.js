import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

const apiOrigin = process.env.ASKMYDOCS_API_ORIGIN || 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react(), tailwind()],
  server: {
    proxy: {
      '/api': apiOrigin,
      '/health': apiOrigin,
    },
  },
  test: { environment: 'jsdom' },
})
