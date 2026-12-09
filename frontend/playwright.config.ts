import { defineConfig } from '@playwright/test'

/**
 * Smoke tests against the real backend and models (the built frontend is served by FastAPI on :8000).
 * `pnpm e2e` builds the frontend first. Point E2E_BASE_URL at an already running instance to skip the
 * built-in server, e.g. the Vite dev server on :5173.
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  expect: { timeout: 15_000 },
  workers: 1, // one inference lock on the backend: tests share the model
  reporter: [['list']],
  outputDir: 'test-results',
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:8000',
    trace: 'retain-on-failure',
    viewport: { width: 1280, height: 800 },
  },
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : {
        command: '.venv/bin/uvicorn backend.main:app --port 8000 --log-level warning',
        cwd: '..',
        url: 'http://localhost:8000/api/health',
        reuseExistingServer: true,
        timeout: 60_000,
      },
})
