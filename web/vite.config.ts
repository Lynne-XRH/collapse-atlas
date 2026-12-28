import { defineConfig } from 'vite'
export default defineConfig(({ command }) => ({
  base: './',
  define: command === 'serve' ? { __ARENA_ONLY__: false } : {},
  server: { host: '127.0.0.1', fs: { strict: true, allow: ['.'] } },
  build: { sourcemap: false, assetsInlineLimit: 0 },
}))
