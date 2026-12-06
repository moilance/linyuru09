import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

type RoleFixture = {
  role: string
  username: string
  password: string
  projectId: string
  canImport: boolean
  allowedCapabilityCount: number
  heroAction: string
}

const fixturePath = process.env.AQUA_E2E_FIXTURE_FILE
  ?? resolve(process.cwd(), '..', 'storage', 'local_test_fixtures', 'role-fixtures.json')

let fixtures: RoleFixture[]
try {
  fixtures = JSON.parse(readFileSync(fixturePath, 'utf-8')) as RoleFixture[]
} catch (error) {
  throw new Error(
    `Missing generated OIDC E2E fixture at ${fixturePath}. Run `
    + '`python scripts/generate_local_oidc_fixtures.py` before starting Keycloak.',
    { cause: error },
  )
}

if (fixtures.some((fixture) => !fixture.password || fixture.password.length < 16)) {
  throw new Error('Generated OIDC E2E fixture does not contain a valid runtime password.')
}

async function login(page: Page, fixture: RoleFixture): Promise<void> {
  await page.goto('/')
  await page.getByRole('button', { name: /使用本機 OIDC 登入/ }).click()
  await page.getByRole('textbox', { name: 'Username or email' }).fill(fixture.username)
  await page.getByRole('textbox', { name: 'Password' }).fill(fixture.password)
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page).toHaveURL('http://127.0.0.1:5173/')
  await expect(page.locator('.auth-identity')).toHaveText(`${fixture.role} · ${fixture.projectId}`)
}

for (const fixture of fixtures) {
  test(`role ${fixture.role} sees only its permitted operations`, async ({ page }) => {
    await login(page, fixture)

    if ((page.viewportSize()?.width ?? 1024) <= 500) {
      const hasHorizontalOverflow = await page.evaluate(() => (
        document.documentElement.scrollWidth > document.documentElement.clientWidth + 1
      ))
      expect(hasHorizontalOverflow).toBe(false)
      await expect(page.locator('.rail')).toBeVisible()
    }

    const roleCard = page.locator('.role-card')
    await expect(roleCard).toContainText(fixture.role)
    await expect(roleCard.locator('.capability-chip.allowed')).toHaveCount(fixture.allowedCapabilityCount)

    await expect(page.getByRole('button', { name: new RegExp(fixture.heroAction) })).toBeVisible()
    const fileInput = page.locator('#file')
    if (fixture.canImport) {
      await expect(fileInput).toBeEnabled()
      await expect(page.getByText(/角色 .* 僅可查看資料/)).toHaveCount(0)
    } else {
      await expect(fileInput).toBeDisabled()
      await expect(page.getByText(/角色 .* 僅可查看資料/)).toBeVisible()
    }

    await page.getByRole('button', { name: '運維驗收' }).click()
    await expect(page.getByRole('heading', { name: '運維驗收狀態' })).toBeVisible()
    await expect(page.locator('.operations-hero').getByText('SYNTHETIC_ONLY', { exact: true })).toBeVisible()

    await page.getByRole('button', { name: '通知中心' }).click()
    await expect(page.getByRole('heading', { name: '工作通知' })).toBeVisible()
    await expect(page.locator('.notification-workspace')).toContainText(/database notification center|目前沒有通知|可供檢查的研究草稿/)

    const auditNav = page.getByRole('button', { name: '稽核歷程' })
    if (fixture.role === 'system_admin') {
      await expect(auditNav).toBeEnabled()
      await auditNav.click()
      await expect(page.locator('.audit-workspace').getByRole('heading', { name: '稽核歷程', level: 2 })).toBeVisible()
      await expect(page.locator('.audit-workspace')).toContainText(/project 稽核事件|目前沒有稽核事件|操作紀錄/)
    } else {
      await expect(auditNav).toBeDisabled()
    }

    await page.getByRole('button', { name: '登出' }).click()
    await expect(page.getByRole('button', { name: /使用本機 OIDC 登入/ })).toBeVisible()
  })
}

