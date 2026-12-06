import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

type RoleFixture = { role: string; username: string; password: string; projectId: string }

const fixturePath = process.env.AQUA_E2E_FIXTURE_FILE
  ?? resolve(process.cwd(), '..', 'storage', 'local_test_fixtures', 'role-fixtures.json')
const fixtures = JSON.parse(readFileSync(fixturePath, 'utf-8')) as RoleFixture[]
const importer = fixtures.find((fixture) => fixture.role === 'importer')
const pi = fixtures.find((fixture) => fixture.role === 'pi')
if (!importer || !pi) throw new Error('Missing generated importer or PI fixture.')

async function login(page: Page, fixture: RoleFixture): Promise<void> {
  await page.goto('/')
  await page.getByRole('button', { name: /使用本機 OIDC 登入/ }).click()
  await page.getByRole('textbox', { name: 'Username or email' }).fill(fixture.username)
  await page.getByRole('textbox', { name: 'Password' }).fill(fixture.password)
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page.locator('.auth-identity')).toHaveText(`${fixture.role} · ${fixture.projectId}`)
}

test('PI prepares a QC snapshot and queues a locked research job', async ({ page }, testInfo) => {
  const suffix = `${testInfo.project.name}-${Date.now()}`.replace(/[^a-z0-9]+/gi, '-').toUpperCase()
  const template = readFileSync(resolve(process.cwd(), 'e2e', 'fixtures', 'synthetic-intake.csv'), 'utf-8')
  const csv = template.replaceAll('FILE-P11-001', `FILE-P12-${suffix}-001`).replaceAll('FILE-P11-002', `FILE-P12-${suffix}-002`).replaceAll('P11-FILE', `P12-${suffix}-FILE`)

  await login(page, importer)
  await page.getByRole('button', { name: '資料收件', exact: true }).click()
  await page.locator('#intake-file').setInputFiles({ name: `synthetic-research-prep-${suffix}.csv`, mimeType: 'text/csv', buffer: Buffer.from(csv) })
  await page.getByRole('button', { name: '執行 Preflight', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('Preflight 完成')
  await page.getByRole('button', { name: '確認提交', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('已提交收件：QC_PASS')
  await page.getByRole('button', { name: '登出' }).click()
  await expect(page.getByRole('button', { name: /使用本機 OIDC 登入/ })).toBeVisible()

  await login(page, pi)
  await page.getByRole('button', { name: '研究工作', exact: true }).click()
  await expect(page.locator('.research-preparation-panel')).toContainText('研究資料準備')
  const batch = page.locator('.prep-import-row').filter({ hasText: `synthetic-research-prep-${suffix}.csv` })
  await expect(batch).toBeVisible()
  await batch.locator('input[type="checkbox"]').check()
  await page.locator('#snapshot-name').fill(`P12 ${suffix} snapshot`)
  await page.locator('#snapshot-note').fill('Independent PI review of the QC-passed synthetic intake.')
  await page.getByRole('button', { name: '檢查選取資料集', exact: true }).click()
  await expect(page.locator('.selection-preview')).toContainText('可建立 snapshot')
  await page.getByRole('button', { name: '建立 FROZEN snapshot', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('研究 snapshot 已凍結')
  await expect(page.locator('#job-snapshot')).toContainText(`P12 ${suffix} snapshot`)

  await page.selectOption('#job-type', 'biostatistics')
  await page.getByRole('button', { name: '送入背景研究工作', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('研究工作已入列')
  await expect(page.getByRole('status')).toContainText('LOCKED')
  await expect(page.locator('.research-preparation-panel')).toContainText('MANIFEST')
})
