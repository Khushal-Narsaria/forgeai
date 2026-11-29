import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The built UI is served by FastAPI from web/dist. In dev, /api is proxied to the running backend.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: '/app/',
  resolve: { alias: { '@': path.resolve(__dirname, './src') } },
  build: { outDir: '../web/dist', emptyOutDir: true, chunkSizeWarningLimit: 900 },
  server: { port: 5180, proxy: { '/api': 'http://127.0.0.1:7860' } },
})
