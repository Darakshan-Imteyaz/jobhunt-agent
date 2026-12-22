import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The production build is served by the Python backend from backend/jobagent/static.
// In development run `python -m jobagent --server` (port 8765, token from JOBAGENT_DEV_TOKEN)
// and `VITE_DEV_TOKEN=<same token> npm run dev`.
export default defineConfig({
  plugins: [react()],
  base: './',
  build: {
    outDir: 'backend/jobagent/static',
    emptyOutDir: true,
    chunkSizeWarningLimit: 900,
  },
  server: {
    proxy: { '/api': 'http://127.0.0.1:8765' },
  },
})
