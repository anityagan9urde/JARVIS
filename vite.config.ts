import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'

// The dev server needs eval and a websocket for hot reload. The built page gets neither.
function productionPolicy(): Plugin {
  return {
    name: 'jarvis-production-policy',
    apply: 'build',
    transformIndexHtml(html) {
      const tightened = html
        .replace(" 'unsafe-eval'", '')
        .replace(' ws://127.0.0.1:5173', '')
      if (tightened.includes('unsafe-eval') || tightened.includes('ws://')) {
        throw new Error('Could not tighten the Content-Security-Policy for the production build')
      }
      return tightened
    },
  }
}

export default defineConfig({
  plugins: [react(), productionPolicy()],
  base: './',
  build: { rollupOptions: { input: { main: 'index.html', eye: 'eye.html' } } },
  server: { host: '127.0.0.1', port: 5173, strictPort: true },
})
