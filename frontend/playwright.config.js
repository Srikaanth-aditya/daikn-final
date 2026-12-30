import { defineConfig, devices } from '@playwright/test';

/**
 * End-to-end tests against the real stack: the React app and the API.
 *
 * The API is started by the webServer hook below, so a test run exercises
 * the same process a user would talk to.
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: 'http://127.0.0.1:8000',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: '.venv/bin/python -m uvicorn web_server:app --host 127.0.0.1 --port 8000 --log-level warning',
    cwd: '../backend',
    url: 'http://127.0.0.1:8000',
    reuseExistingServer: true,
    timeout: 120_000,
  },
});
