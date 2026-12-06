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
  await page.getByRole('button', { name: /使用本機 OIDC 登入/ }).click()
  await page.getByRole('textbox', { name: 'Username or email' }).fill(fixture.username)
  await page.getByRole('textbox', { name: 'Password' }).fill(fixture.password)
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page.locator('.auth-identity')).toHaveText(`${fixture.role} · ${fixture.projectId}`)
}

async function runIndependentWorker(jobId: string): Promise<string> {
  const secretPath = resolve(root, 'local-oidc', 'local-secrets.json')
  const secrets = JSON.parse(readFileSync(secretPath, 'utf-8')) as LocalSecretFixture
  const result = await execFile(resolve(root, '.venv', 'bin', 'python'), [resolve(root, 'run_p2_worker.py'), '--job-id', jobId], {
    cwd: root,
    timeout: 120_000,
    maxBuffer: 10 * 1024 * 1024,
    env: { ...process.env, SYNTHETIC_MODE: 'true', AUTH_MODE: 'oidc', SECRET_PROVIDER: 'local_file', LOCAL_SECRET_FILE: secretPath, DATABASE_URL: secrets.DATABASE_URL, CELERY_BROKER_URL: secrets.CELERY_BROKER_URL, CELERY_RESULT_BACKEND: secrets.CELERY_RESULT_BACKEND },
  })
  return result.stdout
}

test('selected species CSV completes intake, snapshot, job and result handoff', async ({ page }, testInfo) => {
  test.setTimeout(120_000)
  const species = testInfo.project.name === 'mobile'
    ? { id: 'hard-clam', commonName: '文蛤' }
    : testInfo.project.name === 'chrome'
      ? { id: 'oyster', commonName: '牡蠣' }
      : { id: 'white-shrimp', commonName: '白蝦' }

  await login(page, importer)
  await page.getByRole('button', { name: '研究工作', exact: true }).click()
  await page.getByRole('button', { name: new RegExp(species.commonName) }).first().click()
  await page.getByRole('button', { name: '送入資料收件', exact: true }).click()
  await expect(page.getByRole('status')).toContainText(new RegExp(`(${species.id} CSV 已送入資料收件：Preflight READY|${species.id} CSV 已有可追溯收件批次)`))
  const confirm = page.getByRole('button', { name: `確認提交 ${species.commonName} CSV`, exact: true })
  if (await confirm.count() && await confirm.isVisible()) {
    await confirm.click()
    await expect(page.getByRole('status')).toContainText(`已提交 ${species.id} 收件：QC_PASS`)
  }
  await page.getByRole('button', { name: '登出' }).click()
  await expect(page.getByRole('button', { name: /使用本機 OIDC 登入/ })).toBeVisible()

  await login(page, pi)
  await page.getByRole('button', { name: '研究工作', exact: true }).click()
  await page.getByRole('button', { name: new RegExp(species.commonName) }).first().click()
  const flow = page.getByRole('region', { name: '物種資料研究流程' })
  await expect(flow).toContainText(`${species.id}-synthetic-demo.csv`)
  if (await flow.getByText('Plotly、模型卡與驗證狀態已載入', { exact: true }).count()) {
    await expect(page.locator('.release-seal')).toContainText('LOCKED')
    return
  }
  await flow.getByRole('button', { name: `驗證 ${species.commonName} manifest`, exact: true }).click()
  await expect(page.locator('.selection-preview')).toContainText('可建立 snapshot')
  await flow.getByRole('button', { name: `建立 ${species.commonName} snapshot`, exact: true }).click()
  await expect(page.getByRole('status')).toContainText('研究 snapshot 已凍結')

  const jobResponse = page.waitForResponse((response) => response.url().endsWith('/api/v1/analysis-jobs') && response.request().method() === 'POST')
  await flow.getByRole('button', { name: `建立 ${species.commonName} analysis job`, exact: true }).click()
  await expect(page.getByRole('status')).toContainText('研究工作已入列')
  const jobPayload = await (await jobResponse).json() as { job?: { id?: string } }
  const jobId = jobPayload.job?.id
  expect(jobId).toMatch(/^job[_-]/)
  expect(await runIndependentWorker(jobId as string)).toContain('"status": "SUCCEEDED"')

  await flow.getByRole('button', { name: '重新整理研究狀態', exact: true }).click()
  await expect(page.locator('.research-result-grid')).toBeVisible({ timeout: 30_000 })
  await expect(flow).toContainText('Plotly、模型卡與驗證狀態已載入')
  await expect(page.locator('.research-workspace')).toContainText('SYNTHETIC_ONLY')
  await expect(page.locator('.release-seal')).toContainText('LOCKED')
  await expect(page.locator('.reproducibility-panel')).toContainText(`${species.id}-synthetic-demo.csv`)
  await expect(page.locator('.release-gate-panel')).toContainText('發布狀態：LOCKED')
})

test('species flow remains readable on a phone viewport', async ({ page }) => {
  await login(page, pi)
  await page.getByRole('button', { name: '研究工作', exact: true }).click()
  await expect(page.getByRole('region', { name: '合成物種資料集目錄' })).toBeVisible()
  await expect(page.getByRole('region', { name: '物種資料研究流程' })).toBeVisible()
  await expect(page.locator('.species-flow-steps')).toBeVisible()
})
