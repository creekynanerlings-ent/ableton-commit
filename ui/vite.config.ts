import { defineConfig } from 'vite'
import { svelte } from '@sveltejs/vite-plugin-svelte'

// Built into the Python package: `acm serve` serves it. While developing,
// `npm run dev` proxies the API to a running `acm serve`.
export default defineConfig({
  plugins: [svelte()],
  base: './',
  build: {
    outDir: '../src/abletoncommit/server/web',
    emptyOutDir: true,
    target: 'es2020', // Max's jweb (Chromium) and current browsers
  },
  server: {
    proxy: { '/api': 'http://127.0.0.1:8765' },
  },
  test: {
    environment: 'jsdom',
    globals: true, // (testing-library cleans up after each test)
    include: ['src/**/*.test.ts'],
  },
  resolve: process.env.VITEST ? { conditions: ['browser'] } : undefined,
})
