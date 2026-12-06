import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

type RoleFixture = { role: string; username: string; password: string; projectId: string }
const root = resolve(process.cwd(), '..')
const fixturePath = process.env.AQUA_E2E_FIXTURE_FILE
  ?? resolve(root, 'storage', 'local_test_fixtures', 'role-fixtures.json')
const fixtures = JSON.parse(readFileSync(fixturePath, 'utf-8')) as RoleFixture[]
const admin = fixtures.find((fixture) => fixture.role === 'system_admin')
if (!admin) throw new Error('Missing generated system_admin fixture.')

async function login(page: Page): Promise<void> {
  await page.goto('/')
  await page.getByRole('button', { name: /使用本機 OIDC 登入/ }).click()
  await page.getByRole('textbox', { name: 'Username or email' }).fill(admin.username)
  await page.getByRole('textbox', { name: 'Password' }).fill(admin.password)
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page.locator('.auth-identity')).toHaveText(`${admin.role} · ${admin.projectId}`)
}

test('system admin can distinguish the research workspace from platform management', async ({ page }) => {
  await login(page)

  await expect(page.getByRole('navigation', { name: '研究工作台' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: '平台管理' })).toBeVisible()
  await expect(page.getByRole('heading', { name: '研究資料工作台', level: 2 })).toBeVisible()
  await expect(page.getByRole('region', { name: '研究工作流程' })).toContainText('收進資料')
  await expect(page.locator('.workspace-hero .release-lock')).toContainText('研究結果不可發布')

  await page.getByRole('button', { name: '失敗任務', exact: true }).click()
  await expect(page.getByRole('heading', { name: '失敗任務', level: 2 })).toBeVisible()
  await expect(page.getByRole('region', { name: '失敗背景工作' })).toContainText('執行 reconciliation')
  await expect(page.getByText(/reconciliation 只修復 durable 狀態/)).toBeVisible()
})
