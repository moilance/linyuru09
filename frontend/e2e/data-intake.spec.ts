import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

type RoleFixture = { role: string; username: string; password: string; projectId: string }

const fixturePath = process.env.AQUA_E2E_FIXTURE_FILE
  ?? resolve(process.cwd(), '..', 'storage', 'local_test_fixtures', 'role-fixtures.json')
const fixtures = JSON.parse(readFileSync(fixturePath, 'utf-8')) as RoleFixture[]
const importer = fixtures.find((fixture) => fixture.role === 'importer')
if (!importer) throw new Error('Missing generated importer fixture.')

async function login(page: Page, fixture: RoleFixture): Promise<void> {
  await page.goto('/')
  await page.getByRole('button', { name: /使用本機 OIDC 登入/ }).click()
  await page.getByRole('textbox', { name: 'Username or email' }).fill(fixture.username)
  await page.getByRole('textbox', { name: 'Password' }).fill(fixture.password)
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page.locator('.auth-identity')).toHaveText(`${fixture.role} · ${fixture.projectId}`)
}

test('importer completes manual CSV, IoT, QC provenance and Plotly flow', async ({ page }, testInfo) => {
  await login(page, importer)
  await page.getByRole('button', { name: '資料收件', exact: true }).click()
  await expect(page.locator('h1')).toHaveText('資料收件')

  const projectSuffix = testInfo.project.name.replace(/[^a-z0-9]+/gi, '-').toUpperCase()
  const csvTemplate = readFileSync(resolve(process.cwd(), 'e2e', 'fixtures', 'synthetic-intake.csv'), 'utf-8')
  const csv = csvTemplate.replaceAll('FILE-P11-001', `FILE-P11-${projectSuffix}-001`).replaceAll('FILE-P11-002', `FILE-P11-${projectSuffix}-002`)
  await page.locator('#intake-file').setInputFiles({ name: `synthetic-intake-${projectSuffix}.csv`, mimeType: 'text/csv', buffer: Buffer.from(csv) })
  await page.getByRole('button', { name: '執行 Preflight', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('Preflight 完成')
  await expect(page.locator('.preflight')).toContainText('READY')
  await page.getByRole('button', { name: '確認提交', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('已提交收件：QC_PASS')
  await expect(page.locator('.provenance-panel')).toContainText('SHA-256')

  await page.getByRole('button', { name: '送出 IoT 事件', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('IoT 已持久化後回應：ACCEPTED')

  await page.getByRole('button', { name: '品質管理', exact: true }).click()
  await expect(page.locator('h1')).toHaveText('品質管理')
  await expect(page.getByText('QC PASS observations', { exact: true })).toBeVisible()
  await expect(page.locator('.quality-table-panel .batch-table-row').first()).toContainText('QC_PASS')
  await page.locator('.quality-table-panel .batch-table-row').first().click()
  await expect(page.locator('[aria-label="批次品質詳細資料"]')).toContainText('ORIGINAL RETAINED')

  await page.getByRole('button', { name: '時間序列', exact: true }).click()
  await expect(page.locator('h1')).toHaveText('時間序列')
  await expect(page.locator('.series-chart-panel .js-plotly-plot')).toBeVisible()
  await expect(page.getByText(/source: PostgreSQL observation query/)).toBeVisible()
  await expect(page.getByText(/points · no gap smoothing/)).toBeVisible()
})
