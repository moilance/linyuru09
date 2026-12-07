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

test('viewer can search and filter the project research job directory', async ({ page }) => {
  await login(page)
  await page.getByRole('button', { name: '研究工作', exact: true }).click()

  const directory = page.getByRole('region', { name: '研究工作目錄' })
  await expect(directory).toBeVisible()
  await expect(directory.getByRole('textbox', { name: '搜尋研究工作' })).toBeVisible()
  await expect(directory.getByRole('combobox', { name: '篩選研究工作狀態' })).toBeVisible()
  await directory.getByRole('combobox', { name: '篩選研究工作狀態' }).selectOption('SUCCEEDED')
  await directory.getByRole('textbox', { name: '搜尋研究工作' }).fill('not-a-real-job')
  await expect(directory).toContainText(/找不到符合條件的研究工作。|目前尚無研究工作；完成 snapshot 驗證後即可建立。/)
  await expect(page.locator('html')).toHaveJSProperty('scrollWidth', await page.locator('html').evaluate((node) => node.clientWidth))
})
