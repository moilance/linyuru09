import { expect, test, type Page } from '@playwright/test'

type RoleFixture = {
  role: string
  username: string
  password: string
  projectId: string
  canImport: boolean
  allowedCapabilityCount: number
  heroAction: RegExp
}

const fixtures: RoleFixture[] = [
  { role: 'viewer', username: 'local-viewer-other-project', password: 'local-test-password', projectId: 'OTHER-PROJECT', canImport: false, allowedCapabilityCount: 1, heroAction: /查看收件/ },
  { role: 'importer', username: 'local-importer', password: 'local-test-password', projectId: 'SYNTHETIC-PROJECT', canImport: true, allowedCapabilityCount: 2, heroAction: /開始收件/ },
  { role: 'analyst', username: 'local-analyst', password: 'local-test-password', projectId: 'SYNTHETIC-PROJECT', canImport: false, allowedCapabilityCount: 2, heroAction: /查看收件/ },
  { role: 'pi', username: 'local-pi', password: 'local-test-password', projectId: 'SYNTHETIC-PROJECT', canImport: false, allowedCapabilityCount: 4, heroAction: /查看收件/ },
  { role: 'qc_reviewer', username: 'local-qc-reviewer', password: 'local-test-password', projectId: 'SYNTHETIC-PROJECT', canImport: true, allowedCapabilityCount: 3, heroAction: /開始收件/ },
  { role: 'system_admin', username: 'local-system-admin', password: 'local-test-password', projectId: 'SYNTHETIC-PROJECT', canImport: true, allowedCapabilityCount: 5, heroAction: /開始收件/ },
]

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

    const roleCard = page.locator('.role-card')
    await expect(roleCard).toContainText(fixture.role)
    await expect(roleCard.locator('.capability-chip.allowed')).toHaveCount(fixture.allowedCapabilityCount)

    await expect(page.getByRole('button', { name: fixture.heroAction })).toBeVisible()
    const fileInput = page.locator('#file')
    if (fixture.canImport) {
      await expect(fileInput).toBeEnabled()
      await expect(page.getByText(/角色 .* 僅可查看資料/)).toHaveCount(0)
    } else {
      await expect(fileInput).toBeDisabled()
      await expect(page.getByText(/角色 .* 僅可查看資料/)).toBeVisible()
    }

    await page.getByRole('button', { name: '登出' }).click()
    await expect(page.getByRole('button', { name: /使用本機 OIDC 登入/ })).toBeVisible()
  })
}

