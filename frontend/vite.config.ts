import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // Phase 1 will add a proxy for `/runs` -> http://127.0.0.1:8000 so the
    // browser's EventSource can hit the FastAPI backend without CORS friction.
  },
})
