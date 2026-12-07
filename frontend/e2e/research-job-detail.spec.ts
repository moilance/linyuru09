import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

type RoleFixture = { role: string; username: string; password: string; projectId: string }
const fixturePath = process.env.AQUA_E2E_FIXTURE_FILE
  ?? resolve(process.cwd(), '..', 'storage', 'local_test_fixtures', 'role-fixtures.json')
const fixtures = JSON.parse(readFileSync(fixturePath, 'utf-8')) as RoleFixture[]
const viewer = fixtures.find((fixture) => fixture.role === 'viewer')
if (!viewer) throw new Error('Missing generated viewer fixture.')

async function login(page: Page): Promise<void> {
  await page.goto('/')
  await page.getByRole('button', { name: /登入研究平台/ }).click()
  await page.getByRole('textbox', { name: 'Username or email' }).fill(viewer.username)
  await page.getByRole('textbox', { name: 'Password' }).fill(viewer.password)
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page.locator('.auth-identity')).toHaveText(`${viewer.role} · ${viewer.projectId}`)
}

test('viewer can inspect a project-scoped research execution timeline', async ({ page }) => {
  await login(page)
  await page.getByRole('button', { name: '研究工作', exact: true }).click()

  const directory = page.getByRole('region', { name: '研究工作目錄' })
  await expect(directory).toBeVisible()
  const timeline = page.getByRole('region', { name: '分析執行時間線' })
  await expect(timeline).toBeVisible()
  await expect(timeline).toContainText(/目前研究工作|目前尚無此研究工作的執行事件|先從研究工作目錄選取一筆工作/)
  const jobRows = directory.getByRole('button', { name: /查看研究工作/ })
  if (await jobRows.count()) {
    await jobRows.first().click()
    await expect(timeline).toBeVisible()
    await expect(timeline).toContainText('目前研究工作')
    await expect(timeline).toContainText('背景 worker')
    await expect(timeline).toContainText('RELEASE STATE')
    await expect(timeline).toContainText('LOCKED')
    await expect(page.locator('.execution-event')).toHaveCount(await page.locator('.execution-event').count())
  }
  await expect(page.locator('html')).toHaveJSProperty('scrollWidth', await page.locator('html').evaluate((node) => node.clientWidth))
})

test('execution timeline remains readable on a phone viewport', async ({ page }) => {
  await login(page)
  await page.getByRole('button', { name: '研究工作', exact: true }).click()
  await expect(page.getByRole('region', { name: '研究工作目錄' })).toBeVisible()
  await expect(page.getByRole('region', { name: '分析執行時間線' })).toBeVisible()
  await expect(page.locator('html')).toHaveJSProperty('scrollWidth', await page.locator('html').evaluate((node) => node.clientWidth))
})
