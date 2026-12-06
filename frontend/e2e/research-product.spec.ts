import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

type RoleFixture = { role: string; username: string; password: string; projectId: string }
const fixturePath = process.env.AQUA_E2E_FIXTURE_FILE
  ?? resolve(process.cwd(), '..', 'storage', 'local_test_fixtures', 'role-fixtures.json')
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

test('research workspace exposes a product-grade species catalog and traceable result sections', async ({ page }) => {
  await login(page)
  await page.getByRole('button', { name: '研究工作' }).click()

  await expect(page.getByRole('region', { name: '合成物種資料集目錄' })).toBeVisible()
  await expect(page.locator('.demo-species-choice')).toHaveCount(4)
  await expect(page.locator('.demo-species-explorer')).toContainText('白蝦')
  await expect(page.locator('.demo-species-explorer')).toContainText('文蛤')
  await expect(page.locator('.demo-species-explorer')).toContainText('牡蠣')
  await expect(page.locator('.demo-species-explorer')).toContainText('大型藻類')
  await expect(page.locator('.demo-species-explorer')).toContainText('SYNTHETIC_ONLY')
  await expect(page.locator('.demo-species-explorer')).toContainText('研究結果不可發布')

  await page.getByRole('button', { name: /文蛤/ }).click()
  await expect(page.locator('.demo-species-detail')).toContainText('文蛤')
  await expect(page.locator('.demo-species-detail')).toContainText('Meretrix lusoria')
  await expect(page.locator('.demo-chart-wrap .js-plotly-plot')).toBeVisible()
  await expect(page.locator('.research-section-nav')).toContainText('執行詳情')
  await expect(page.locator('#run-detail')).toBeVisible()
  const modelCard = page.locator('#model-card')
  if (await modelCard.count()) {
    await expect(modelCard).toContainText('模型卡與適用範圍')
  } else {
    await expect(page.locator('.research-empty-panel')).toContainText('尚無已驗證研究輸出')
  }
  await expect(page.locator('#provenance')).toBeVisible()
  await expect(page.locator('#release-gate')).toContainText('LOCKED')
})

test('species demo CSV is downloadable from the research workspace', async ({ page }) => {
  await login(page)
  await page.getByRole('button', { name: '研究工作' }).click()
  await page.getByRole('button', { name: /牡蠣/ }).click()

  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: '下載 CSV', exact: true }).click()
  const download = await downloadPromise
  expect(download.suggestedFilename()).toBe('oyster-synthetic-demo.csv')
})
