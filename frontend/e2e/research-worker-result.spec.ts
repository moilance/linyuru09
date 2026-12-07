import { execFile as nodeExecFile } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { promisify } from 'node:util'
import { resolve } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

type RoleFixture = { role: string; username: string; password: string; projectId: string }
type LocalSecretFixture = { DATABASE_URL?: string; CELERY_BROKER_URL?: string; CELERY_RESULT_BACKEND?: string }

const execFile = promisify(nodeExecFile)
const root = resolve(process.cwd(), '..')
const fixturePath = process.env.AQUA_E2E_FIXTURE_FILE
  ?? resolve(root, 'storage', 'local_test_fixtures', 'role-fixtures.json')
const fixtures = JSON.parse(readFileSync(fixturePath, 'utf-8')) as RoleFixture[]
const importer = fixtures.find((fixture) => fixture.role === 'importer')
const pi = fixtures.find((fixture) => fixture.role === 'pi')
if (!importer || !pi) throw new Error('Missing generated importer or PI fixture.')

async function login(page: Page, fixture: RoleFixture): Promise<void> {
  await page.goto('/')
  await page.getByRole('button', { name: /登入研究平台/ }).click()
  await page.getByRole('textbox', { name: 'Username or email' }).fill(fixture.username)
  await page.getByRole('textbox', { name: 'Password' }).fill(fixture.password)
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page.locator('.auth-identity')).toHaveText(`${fixture.role} · ${fixture.projectId}`)
}

async function runIndependentWorker(jobId: string): Promise<string> {
  const secretPath = resolve(root, 'local-oidc', 'local-secrets.json')
  const secrets = JSON.parse(readFileSync(secretPath, 'utf-8')) as LocalSecretFixture
  const python = resolve(root, '.venv', 'bin', 'python')
  const worker = resolve(root, 'run_p2_worker.py')
  const result = await execFile(python, [worker, '--job-id', jobId], {
    cwd: root,
    timeout: 120_000,
    maxBuffer: 10 * 1024 * 1024,
    env: {
      ...process.env,
      SYNTHETIC_MODE: 'true',
      AUTH_MODE: 'oidc',
      SECRET_PROVIDER: 'local_file',
      LOCAL_SECRET_FILE: secretPath,
      DATABASE_URL: secrets.DATABASE_URL,
      CELERY_BROKER_URL: secrets.CELERY_BROKER_URL,
      CELERY_RESULT_BACKEND: secrets.CELERY_RESULT_BACKEND,
    },
  })
  return result.stdout
}

test('independent local worker persists verified result for the React workspace', async ({ page }, testInfo) => {
  test.setTimeout(120_000)
  const suffix = `${testInfo.project.name}-${Date.now()}`.replace(/[^a-z0-9]+/gi, '-').toUpperCase()
  const template = readFileSync(resolve(process.cwd(), 'e2e', 'fixtures', 'synthetic-intake.csv'), 'utf-8')
  const csv = template.replaceAll('FILE-P11-001', `FILE-P13-${suffix}-001`).replaceAll('FILE-P11-002', `FILE-P13-${suffix}-002`).replaceAll('P11-FILE', `P13-${suffix}-FILE`)

  await login(page, importer)
  await page.getByRole('button', { name: '資料收件', exact: true }).click()
  await page.locator('#intake-file').setInputFiles({ name: `synthetic-worker-result-${suffix}.csv`, mimeType: 'text/csv', buffer: Buffer.from(csv) })
  await page.getByRole('button', { name: '執行 Preflight', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('Preflight 完成')
  await page.getByRole('button', { name: '確認提交', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('已提交收件：QC_PASS')
  await page.getByRole('button', { name: '登出' }).click()
  await expect(page.getByRole('button', { name: /登入研究平台/ })).toBeVisible()

  await login(page, pi)
  await page.getByRole('button', { name: '研究工作', exact: true }).click()
  const batch = page.locator('.prep-import-row').filter({ hasText: `synthetic-worker-result-${suffix}.csv` })
  await expect(batch).toBeVisible()
  await batch.locator('input[type="checkbox"]').check()
  await page.locator('#snapshot-name').fill(`P13 ${suffix} snapshot`)
  await page.locator('#snapshot-note').fill('Independent local worker result acceptance for synthetic research output.')
  await page.getByRole('button', { name: '檢查選取資料集', exact: true }).click()
  await expect(page.locator('.selection-preview')).toContainText('可建立 snapshot')
  await page.getByRole('button', { name: '建立 FROZEN snapshot', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('研究 snapshot 已凍結')
  await page.selectOption('#job-type', 'biostatistics')
  const jobResponsePromise = page.waitForResponse((response) => response.url().endsWith('/api/v1/analysis-jobs') && response.request().method() === 'POST')
  await page.getByRole('button', { name: '送入背景研究工作', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('研究工作已入列')

  const jobPayload = await (await jobResponsePromise).json() as { job?: { id?: string } }
  const jobId = jobPayload.job?.id
  expect(jobId).toMatch(/^job[_-]/)
  const workerOutput = await runIndependentWorker(jobId as string)
  expect(workerOutput).toContain('"status": "SUCCEEDED"')

  await page.locator('.research-status-panel').getByRole('button', { name: '重新整理', exact: true }).click()
  await expect(page.locator('.research-result-grid')).toBeVisible({ timeout: 30_000 })
  await expect(page.locator('.research-chart-panel')).toContainText('verified metric rows')
  await expect(page.locator('.model-card-panel')).toContainText('MODEL CARDS')
  await expect(page.locator('.lifecycle-panel')).toContainText('研究工作生命週期')
  await expect(page.locator('.lifecycle-panel')).toContainText('ANALYSIS_JOB_RUNNING')
  await expect(page.locator('.lifecycle-panel')).toContainText('ANALYSIS_JOB_SUCCEEDED')
  await expect(page.locator('.comparison-panel')).toContainText('研究工作比較')
  await expect(page.locator('.comparison-panel')).toContainText('metric rows來自已驗證研究工作')
  await expect(page.locator('.reproducibility-panel')).toContainText('研究來源與可重現性')
  await expect(page.locator('.reproducibility-panel')).toContainText('SOURCE ARTIFACT INDEX')
  const dossier = page.getByRole('region', { name: '研究結果 dossier' })
  await expect(dossier).toBeVisible()
  await expect(dossier).toContainText('研究結果 dossier')
  await expect(dossier).toContainText('執行證據摘要')
  await expect(dossier).toContainText('研究執行事件')
  await expect(dossier).toContainText('LOCKED')
  await expect(dossier).toContainText('SYNTHETIC_ONLY')
  const pdfDownload = page.waitForEvent('download')
  await dossier.getByRole('button', { name: '下載 PDF dossier', exact: true }).click()
  await expect((await pdfDownload).suggestedFilename()).toMatch(/\.pdf$/)
  await expect(dossier.locator('.dossier-download-audit')).toContainText('PDF', { timeout: 10_000 })
  await expect(dossier.getByRole('button', { name: '下載 JSON dossier', exact: true })).toBeVisible()
  await expect(page.locator('.revision-comparison-panel')).toContainText('研究版本比較')
  await expect(page.locator('.research-workspace')).toContainText('SYNTHETIC_ONLY')
  await expect(page.locator('.release-seal')).toContainText('LOCKED')

  await page.getByRole('button', { name: '通知中心', exact: true }).click()
  await expect(page.locator('.notification-workspace')).toContainText('可供檢查的研究草稿')
  await expect(page.locator('.notification-workspace')).toContainText(jobId as string)
})
