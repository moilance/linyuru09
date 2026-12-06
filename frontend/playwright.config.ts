import { defineConfig, devices } from '@playwright/test'

const browserProject = process.env.CI
  ? { name: 'chromium', use: { ...devices['Desktop Chrome'], browserName: 'chromium' as const } }
  : { name: 'chrome', use: { ...devices['Desktop Chrome'], channel: 'chrome' as const } }

const mobileProject = {
  name: 'mobile',
  use: { ...devices['iPhone 13'], browserName: 'chromium' as const, channel: 'chrome' as const },
}

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  timeout: 45_000,
  expect: { timeout: 8_000 },
  reporter: 'line',
  use: {
    baseURL: 'http://127.0.0.1:5173',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [browserProject, mobileProject],
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 5173',
    url: 'http://127.0.0.1:5173',
    reuseExistingServer: true,
    timeout: 120_000,
  },
})
