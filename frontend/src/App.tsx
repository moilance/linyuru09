import { useEffect, useMemo, useState } from 'react'
import Plot from 'react-plotly.js'
import { api } from './api'
import { AuthProvider, AuthScreen, getAccessToken, useAuth, type AuthUser } from './auth'
import { CAPABILITY_LABELS, capabilitiesForRole, hasCapability, type Capability } from './permissions'

type Dashboard = {
  counts: { observations_total: number; observations_qc_pass: number }
  imports: ImportBatch[]
  kpi_state: string
  scientific_notice: string
}
type ResearchReadiness = { ready_for_snapshot: boolean; scope: string; counts: Record<string, number>; eligible_import_ids: string[]; blocked_reasons: Array<{ code: string; label: string; detail: string }>; source: string; release_state: string; scientific_release: boolean; prediction_release: boolean }
type SnapshotSelectionPreview = { selection: { import_ids: string[]; batch_count: number; scope: string }; checks: Array<{ code: string; label: string; status: 'PASS' | 'BLOCKED'; actual: unknown; required: unknown; detail: string }>; ready_for_freeze: boolean; manifest: { manifest_schema_version: string; origin: string; project_id: string; farm_id?: string | null; import_ids: string[]; observation_ids: string[]; counts: { imports: number; observations: number; qc_pass_observations: number }; qc_status_counts: Record<string, number>; source_sha256: string[]; sources: Array<{ import_id: string; artifact_id?: string | null; filename?: string | null; sha256?: string | null; mapping_version: string }> }; manifest_sha256: string; release_state: string; scientific_release: boolean; prediction_release: boolean; source: string }
type SnapshotManifestVerification = { snapshot: { id: string; name: string; status: string; created_by: string; created_at: string; project_id: string }; verification_status: 'PASS' | 'BLOCKED'; ready_for_research: boolean; manifest_sha256: string; recomputed_manifest_sha256: string; manifest: Record<string, any>; checks: Array<{ code: string; label: string; status: 'PASS' | 'BLOCKED'; actual: unknown; required: unknown; detail: string }>; source_rows: Array<{ import_id: string; artifact_id?: string | null; filename?: string | null; sha256?: string | null; present: boolean; hash_match: boolean }>; scope: string; source: string; release_state: string; scientific_release: boolean; prediction_release: boolean }

type FigurePayload = { figure: any; points: number; variable_code: string; no_data_is_not_zero: boolean }
type QualitySummary = { scope: string; farm_id?: string | null; observations_total: number; missing_values: number; qc_status_counts: Record<string, number>; source_type_counts: Record<string, number>; variables: Array<{ variable_code: string; observations: number; missing_values: number; qc: Record<string, number> }>; figure: any; source: string; no_data_is_not_zero: boolean; release_state: string; scientific_release: boolean; prediction_release: boolean }
type ImportBatch = { id: string; status: string; created_at: string; filename?: string; farm_id?: string | null; pond_id?: string | null; cycle_id?: string | null; created_by?: string; submitted_by?: string | null; submitted_at?: string | null; duplicate_of?: string | null; mapping_version?: string; qc_summary_json?: Record<string, any> }
type ImportDetail = { import: ImportBatch; artifact: { id: string; filename: string; file_type: string; sha256: string; size_bytes: number; received_at: string; received_by: string; source_type: string }; source_provenance: { source_id: string; sha256: string; received_at: string; received_by: string; mapping_version: string; original_retained_read_only: boolean }; preflight?: { status: string; duplicate_of?: string | null; formula_cells?: string[]; macro_present?: boolean }; counts?: Record<string, number> }
type ImportResponse = ImportDetail
type SnapshotItem = { id: string; project_id: string; name: string; created_by: string; created_at: string; status: string; manifest_json: { import_ids?: string[]; observation_ids?: string[]; counts?: { observations?: number }; approval_note?: string }; manifest_sha256: string }
type JobType = 'biostatistics' | 'evolution' | 'ml'
type FreezePayload = { import_ids: string[]; name: string; approval_note: string }
type AnalysisJobPayload = { snapshot_id: string; job_type: JobType; idempotency_key: string; parameters: Record<string, unknown> }
type ResearchJob = { id: string; status: string; job_type: string; snapshot_id?: string; created_at: string; claimed_at?: string | null; heartbeat_at?: string | null; result_json?: Record<string, unknown> | null }
type ModelCard = { cohort: string; tier: string; model_type?: string; train_n?: number; selected_C?: number; feature_count?: number; features?: string[]; data_origin?: string }
type ResearchMetric = { cohort: string; partition: string; tier: string; n?: number; events?: number; brier?: number; auc?: number; ap?: number; log_loss?: number; origin?: string }
type ResearchJobDetail = { job: ResearchJob; worker: string; research_result_available: boolean; scientific_release: boolean }
type ReviewDecision = { id: string; decision: 'APPROVE' | 'RETURN'; reason: string; reviewer_id: string; reviewer_role: string; created_at: string; result_hash: string }
type RevisionItem = { id: string; status: string; snapshot_id: string; created_by: string; created_at: string; revision_no: number; revision_of_job_id?: string | null; revision_note?: string | null; reviews: ReviewDecision[]; is_current: boolean }
type RevisionHistory = { root_job_id: string; current_job_id: string; revisions: RevisionItem[]; release_state: string }
type ResearchResult = { job_id: string; status: string; origin: string; scientific_release: boolean; prediction_release: boolean; engine_entrypoint: string; artifact_root: string; report: Record<string, unknown>; model_cards: ModelCard[]; metrics: ResearchMetric[]; verification: Record<string, unknown>; figure: any; source: string; review: ReviewDecision | null; history?: RevisionHistory | null }
type ReleaseGateCheck = { code: string; label: string; status: 'PASS' | 'BLOCKED'; actual: unknown; required: unknown; detail: string }
type ReleaseGate = { job_id: string; status: string; ready_for_manual_release: boolean; can_publish: boolean; release_state: string; blocking_codes: string[]; checks: ReleaseGateCheck[]; evaluated_at: string }
type NotificationItem = { id: string; job_id: string; kind: string; status: 'UNREAD' | 'READ'; title: string; message: string; created_at: string; read_at?: string | null; payload_json: { job_status?: string; research_state?: string; origin?: string; release_state?: string } }
type NotificationResponse = { notifications: NotificationItem[]; unread_count: number; scope: string; source: string }
type OperationsStatus = {
  status: string
  generated_at: string
  scope: string
  health: { database_mode: string; synthetic_mode: boolean; worker: { celery_connected: boolean; broker_configured: boolean; outbox_enabled: boolean; request_handlers_execute_research: boolean }; p4: { auth_mode: string; secret_provider: string; oidc_configured: boolean; metrics_available: boolean; scientific_release_locked: boolean } }
  jobs: { by_status: Record<string, number>; stale_running: number }
  outbox: { by_status: Record<string, number>; pending: number }
  scheduler: { lease: { holder_id: string; lease_until: string; heartbeat_at: string } | null; watchdog_timeout_seconds: number }
  dead_letters?: { by_status: Record<string, number>; release_locked: boolean }
  release: { origin: string; scientific_release: boolean; prediction_release: boolean; locked: boolean; metric: string }
}
type DeadLetterItem = { id: string; project_id: string; job_id: string; source: string; status: string; reason: string; attempts: number; created_at: string; updated_at: string; resolved_at?: string | null }
type DeadLetterResponse = { scope: string; dead_letters: DeadLetterItem[]; counts: Record<string, number>; release_state: string; scientific_release: boolean; prediction_release: boolean }
type ReconciliationResponse = { status: string; scope: string; scanned: number; dead_lettered: number; confirmed_failed: number; requeued: number; resolved: number; orphaned: number; release_state: string }
type AuditEvent = { id: string; project_id: string; actor_id: string; actor_role: string; action: string; resource_type: string; resource_id: string; reason?: string | null; metadata_json: Record<string, unknown>; created_at: string; event_hash: string }
type AuditResponse = { events: AuditEvent[]; scope: string; source: string; filters: { action?: string | null; resource_type?: string | null; limit: number } }
type AuditIntegrity = { status: 'PASS' | 'BLOCKED'; checked_events: number; invalid_event_ids: string[]; scope: string; release_state: string; scientific_release: boolean; prediction_release: boolean }
type QCHistoryResponse = { import_id: string; current_status: string; events: AuditEvent[]; scope: string; source: string; release_state: string; scientific_release: boolean; prediction_release: boolean }
type LifecycleEvent = AuditEvent & { state: string }
type JobLifecycleResponse = { job_id: string; current_status: string; scope: string; source: string; events: LifecycleEvent[]; release_state: string; scientific_release: boolean; prediction_release: boolean }
type DownloadAuditEvent = { id: string; format: string; actor_id: string; actor_role: string; created_at: string; event_hash: string; metadata: Record<string, unknown> }
type DownloadAuditResponse = { job_id: string; events: DownloadAuditEvent[]; scope: string; source: string; release_state: string; scientific_release: boolean; prediction_release: boolean }
type ComparisonRun = { job_id: string; job_type: string; snapshot_id: string; created_at: string; origin: string; verification_status: string; metrics_count: number; model_card_count: number; release_state: string }
type ResearchComparison = { runs: ComparisonRun[]; metrics: ResearchMetric[]; figure: any; scope: string; source: string; release_state: string; scientific_release: boolean; prediction_release: boolean }
type ProvenanceSource = { import_id: string; status: string; mapping_version: string; artifact_id: string; filename?: string | null; sha256?: string | null; received_at?: string | null }
type ResearchProvenance = { job: { id: string; status: string; job_type: string; created_by: string; created_at: string; snapshot_id: string }; snapshot: { id: string; name: string; status: string; created_by: string; created_at: string; manifest_sha256: string; import_ids: string[]; observation_count: number }; sources: ProvenanceSource[]; output: { origin: string; artifact_root?: string; engine_entrypoint?: string; metrics_count: number; model_card_count: number; verification_status: string; verification: Record<string, unknown> }; lifecycle: { event_count: number; events: Array<{ id: string; action: string; actor_role: string; created_at: string; event_hash: string }> }; reviews: Array<{ id: string; decision: string; reviewer_role: string; created_at: string; result_hash: string }>; scope: string; source: string; release_state: string; scientific_release: boolean; prediction_release: boolean }
type DemoVariable = { code: string; label: string; unit: string }
type DemoSpecies = { id: string; common_name: string; scientific_name: string; group: string; culture_system: string; description: string; accent: string; primary_variable: string; variables: DemoVariable[]; dataset: { observations: number; qc_pass: number; batches: number; ponds: number; coverage_days: number; coverage_start: string; coverage_end: string; qc_rate: number; source: string }; figure: any; rows: number; origin: string; release_state: string; scientific_release: boolean; prediction_release: boolean }
type DemoCatalog = { schema_version: string; scope: string; source: string; origin: string; release_state: string; scientific_release: boolean; prediction_release: boolean; species: DemoSpecies[] }
type DemoFlow = { speciesId: string; importId?: string; importStatus?: string; sourceSha256?: string; snapshotId?: string; jobId?: string }

const navSections = [
  { label: '研究工作台', hint: '資料、品質與研究結果', items: ['總覽', '資料收件', '品質管理', '時間序列', '研究工作', '通知中心'] },
  { label: '平台管理', hint: '服務與權限管理', items: ['運維驗收', '失敗任務', '稽核歷程'] },
]
const navCapability: Record<string, Capability | undefined> = { '資料收件': 'read', '品質管理': 'read', '時間序列': 'read', '研究工作': 'read', '通知中心': 'read', '運維驗收': 'read', '失敗任務': 'admin', '稽核歷程': 'admin' }
const roleLabels: Record<string, string> = { viewer: '資料查看者', importer: '資料收件人', qc_reviewer: '品質審查員', analyst: '研究分析員', pi: '研究主持人', system_admin: '系統管理員' }
const formatNumber = (value: unknown, digits = 2) => typeof value === 'number' ? value.toFixed(digits) : '—'
const formatDate = (value?: string | null) => value ? new Date(value).toLocaleString('zh-TW') : '—'

function DraftReviewPanel({ research, userRole, onReview, onDownload }: { research: ResearchResult; userRole: string; onReview: (decision: 'APPROVE' | 'RETURN', reason: string) => Promise<void>; onDownload: (format: 'csv' | 'pdf' | 'json') => Promise<void> }) {
  const [reason, setReason] = useState('目前僅核准合成資料草稿進入後續發布審查。')
  const [submitting, setSubmitting] = useState(false)
  const reviewed = Boolean(research.review)
  const submit = async (decision: 'APPROVE' | 'RETURN') => {
    if (reason.trim().length < 10) return
    setSubmitting(true)
    try { await onReview(decision, reason.trim()) } finally { setSubmitting(false) }
  }
  return <article className="panel draft-actions-panel" aria-label="研究草稿審查與匯出"><div className="panel-head"><div><div className="panel-kicker">PI REVIEW / DRAFT EXPORT</div><h3>研究草稿審查</h3></div><span className="source-badge">{reviewed ? research.review?.decision : 'PENDING'}</span></div><div className="review-state"><strong>{reviewed ? (research.review?.decision === 'APPROVE' ? 'PI 已核准此版本' : 'PI 已退回此版本') : '等待 PI 審查'}</strong><span>審查決策與結果雜湊會寫入審查歷程。</span>{reviewed && research.review && <small>{research.review.reviewer_role} · {research.review.reviewer_id} · {formatDate(research.review.created_at)}</small>}</div>{!reviewed && userRole === 'pi' && <div className="review-form"><label htmlFor="review-reason">審查理由</label><textarea id="review-reason" value={reason} onChange={(event) => setReason(event.target.value)} minLength={10} maxLength={2000} rows={3} /><div className="review-buttons"><button className="button-primary" disabled={submitting || reason.trim().length < 10} onClick={() => void submit('APPROVE')}>核准研究草稿</button><button className="button-outline" disabled={submitting || reason.trim().length < 10} onClick={() => void submit('RETURN')}>退回研究草稿</button></div></div>}{!reviewed && userRole !== 'pi' && <div className="permission-lock">目前角色可查看研究草稿，但只有 PI 可以提交審查決策。</div>}<div className="export-actions"><button className="button-secondary" disabled={submitting} onClick={() => void onDownload('csv')}>下載 CSV 草稿</button><button className="button-outline" disabled={submitting} onClick={() => void onDownload('pdf')}>下載 PDF 草稿</button><button className="button-quiet" disabled={submitting} onClick={() => void onDownload('json')}>下載 JSON dossier</button></div><div className="lock-note">來源、方法、驗證與版本資料：SYNTHETIC_ONLY · LOCKED。</div></article>
}

function RevisionHistoryPanel({ research, userRole, onCreateRevision }: { research: ResearchResult; userRole: string; onCreateRevision: (reason: string) => Promise<void> }) {
  const [reason, setReason] = useState('已依 PI 退回理由完成修訂，建立下一個研究版本。')
  const [submitting, setSubmitting] = useState(false)
  const history = research.history
  const latest = history?.revisions[history.revisions.length - 1]
  const canCreate = Boolean(latest && latest.id === research.job_id && latest.reviews.at(-1)?.decision === 'RETURN' && ['analyst', 'pi', 'system_admin'].includes(userRole))
  const submit = async () => {
    if (reason.trim().length < 10) return
    setSubmitting(true)
    try { await onCreateRevision(reason.trim()) } finally { setSubmitting(false) }
  }
  return <article className="panel revision-history-panel" aria-label="研究版本歷程"><div className="panel-head"><div><div className="panel-kicker">VERSION LINEAGE</div><h3>研究版本歷程</h3></div><span className="source-badge">{history?.revisions.length ?? 0} versions</span></div>{history?.revisions.length ? <div className="revision-list">{history.revisions.map((item) => { const decision = item.reviews.at(-1); return <div className={`revision-row ${item.is_current ? 'is-current' : ''}`} key={item.id}><div className="revision-marker">v{item.revision_no}</div><div className="revision-copy"><div className="revision-top"><strong>{item.id}</strong><span className={`state-chip state-${item.status.toLowerCase()}`}>{item.status}</span>{decision && <span className={`review-chip ${decision.decision.toLowerCase()}`}>{decision.decision}</span>}{item.is_current && <span className="current-chip">目前輸出</span>}</div><div className="revision-meta"><span>snapshot {item.snapshot_id}</span><span>建立者 {item.created_by}</span><span>{formatDate(item.created_at)}</span></div>{item.revision_note && <p>{item.revision_note}</p>}</div></div> })}</div> : <div className="empty revision-empty">目前研究工作尚無版本鏈。</div>}{canCreate && <div className="revision-form"><label htmlFor="revision-reason">修訂理由</label><textarea id="revision-reason" value={reason} onChange={(event) => setReason(event.target.value)} minLength={10} maxLength={2000} rows={3} /><button className="button-primary" disabled={submitting || reason.trim().length < 10} onClick={() => void submit()}>建立下一個研究版本</button></div>}<div className="lock-note">版本與審查紀錄只新增、不覆寫；目前 release state：LOCKED。</div></article>
}

function RevisionComparisonPanel({ history, comparison, loading, onCompare }: { history: RevisionHistory | null; comparison: ResearchComparison | null; loading: boolean; onCompare: (jobIds: string[]) => Promise<void> }) {
  const revisions = history?.revisions ?? []
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  useEffect(() => {
    const revisionIds = revisions.map((item) => item.id)
    setSelectedIds((current) => {
      const retained = current.filter((id) => revisionIds.includes(id))
      return retained.length ? retained.slice(0, 2) : revisionIds.slice(-2)
    })
  }, [history?.current_job_id, revisions.length])
  const toggle = (jobId: string) => setSelectedIds((current) => current.includes(jobId) ? current.filter((id) => id !== jobId) : current.length >= 2 ? [current[1], jobId] : [...current, jobId])
  const comparedRuns = comparison?.runs.filter((run) => selectedIds.includes(run.job_id)) ?? []
  return <section className="panel revision-comparison-panel" id="revision-comparison" aria-label="研究版本比較"><div className="panel-head"><div><div className="panel-kicker">P43 / REVISION COMPARISON</div><h3>研究版本比較</h3><p className="revision-comparison-intro">選取同一研究工作鏈中的版本，並以 API 已保存的輸出指標比較差異。</p></div><span className="source-badge">{revisions.length} versions</span></div>{revisions.length > 1 ? <><div className="revision-compare-selectors">{revisions.map((item) => { const decision = item.reviews.at(-1); return <label className={`revision-compare-option ${selectedIds.includes(item.id) ? 'is-selected' : ''}`} key={item.id}><input type="checkbox" checked={selectedIds.includes(item.id)} onChange={() => toggle(item.id)} disabled={loading} /><span><strong>v{item.revision_no} · {item.id}</strong><small>snapshot {item.snapshot_id} · {item.status} · {decision?.decision ?? 'PENDING'}</small></span></label> })}</div><div className="revision-compare-actions"><span>最多選取 2 個版本</span><button className="button-secondary" disabled={loading || selectedIds.length < 2} onClick={() => void onCompare(selectedIds)}>{loading ? '比較中…' : '比較選定版本'}</button></div>{comparedRuns.length ? <div className="revision-compare-results">{comparedRuns.map((run) => <div className="revision-compare-result" key={run.job_id}><div><span>版本工作</span><strong>{revisions.find((item) => item.id === run.job_id)?.revision_no ? `v${revisions.find((item) => item.id === run.job_id)?.revision_no}` : run.job_id}</strong></div><div><span>指標</span><strong>{run.metrics_count} rows</strong></div><div><span>模型卡</span><strong>{run.model_card_count}</strong></div><div><span>驗證</span><strong>{run.verification_status}</strong></div></div>)}</div> : <div className="empty revision-compare-empty">選取兩個版本並執行比較，這裡會顯示實際 API 指標摘要。</div>}<div className="lock-note">比較來源：verified research output / metrics.csv · project scope · LOCKED。</div></> : <div className="empty revision-compare-empty">目前研究版本不足兩個；建立新版本後即可進行差異比較。</div>}</section>
}

function ReleaseGatePanel({ gate }: { gate: ReleaseGate }) {
  const passCount = gate.checks.filter((check) => check.status === 'PASS').length
  return <section className="panel release-gate-panel" aria-label="研究結果發布閘門"><div className="panel-head"><div><div className="panel-kicker">P7 / READ-ONLY RELEASE GATE</div><h3>研究結果發布閘門</h3></div><span className={`gate-badge ${gate.status === 'BLOCKED' ? 'blocked' : 'ready'}`}>{gate.status}</span></div><div className="gate-summary"><div><span>評估工作</span><strong>{gate.job_id}</strong></div><div><span>通過條件</span><strong>{passCount} / {gate.checks.length}</strong></div><div><span>阻擋條件</span><strong className={gate.blocking_codes.length ? 'text-alert' : ''}>{gate.blocking_codes.length}</strong></div><div><span>可發布</span><strong>{gate.can_publish ? 'NO' : 'NO · P7 LOCK'}</strong></div></div><div className="gate-check-list">{gate.checks.map((check) => <article className={`gate-check ${check.status === 'PASS' ? 'pass' : 'blocked'}`} key={check.code}><div className="gate-check-top"><strong>{check.label}</strong><span>{check.status}</span></div><div className="gate-check-meta"><code>{check.code}</code><span>actual: {formatGateValue(check.actual)}</span><span>required: {formatGateValue(check.required)}</span></div><p>{check.detail}</p></article>)}</div><div className="lock-note">唯讀評估 · job {gate.job_id} · evaluated {formatDate(gate.evaluated_at)} · 發布狀態：{gate.release_state}。</div></section>
}

function formatGateValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function ResearchPreparationPanel({ imports, snapshots, readiness, selectionPreview, snapshotVerification, canFreeze, canJobs, loading, onValidateSelection, onVerifySnapshot, onFreeze, onCreateJob }: { imports: ImportBatch[]; snapshots: SnapshotItem[]; readiness: ResearchReadiness | null; selectionPreview: SnapshotSelectionPreview | null; snapshotVerification: SnapshotManifestVerification | null; canFreeze: boolean; canJobs: boolean; loading: boolean; onValidateSelection: (importIds: string[]) => Promise<SnapshotSelectionPreview | null>; onVerifySnapshot: (snapshotId: string) => Promise<void>; onFreeze: (payload: FreezePayload) => Promise<SnapshotItem | null>; onCreateJob: (payload: AnalysisJobPayload) => Promise<ResearchJob | null> }) {
  const [selectedImportIds, setSelectedImportIds] = useState<string[]>([])
  const [snapshotName, setSnapshotName] = useState('P12 synthetic research snapshot')
  const [approvalNote, setApprovalNote] = useState('Independent local review of QC-passed synthetic observations.')
  const [selectedSnapshotId, setSelectedSnapshotId] = useState('')
  const [jobType, setJobType] = useState<JobType>('biostatistics')
  const eligibleImports = imports.filter((item) => item.status === 'QC_PASS')

  useEffect(() => {
    if (!selectedSnapshotId && snapshots[0]) setSelectedSnapshotId(snapshots[0].id)
  }, [selectedSnapshotId, snapshots])

  const toggleImport = (importId: string) => {
    setSelectedImportIds((current) => current.includes(importId) ? current.filter((id) => id !== importId) : [...current, importId])
  }

  const previewMatches = Boolean(selectionPreview && selectionPreview.selection.import_ids.length === selectedImportIds.length && selectionPreview.selection.import_ids.every((id, index) => id === selectedImportIds[index]))
  const selectedSnapshot = snapshots.find((snapshot) => snapshot.id === selectedSnapshotId)
  const verificationMatches = Boolean(snapshotVerification && snapshotVerification.snapshot.id === selectedSnapshotId)
  const validateSelection = async () => {
    if (selectedImportIds.length) await onValidateSelection(selectedImportIds)
  }

  const freeze = async () => {
    if (!canFreeze || !previewMatches || !selectionPreview?.ready_for_freeze || selectedImportIds.length === 0 || snapshotName.trim().length < 1 || approvalNote.trim().length < 10) return
    const frozen = await onFreeze({ import_ids: selectedImportIds, name: snapshotName.trim(), approval_note: approvalNote.trim() })
    if (frozen) setSelectedSnapshotId(frozen.id)
    setSelectedImportIds([])
  }

  const createJob = async () => {
    if (!canJobs || !selectedSnapshotId) return
    await onCreateJob({ snapshot_id: selectedSnapshotId, job_type: jobType, idempotency_key: `p13-ui-${selectedSnapshotId}-${jobType}-${Date.now()}`, parameters: { engine_mode: 'demo', stage: 'P13_LOCAL_WORKER_RESULT' } })
  }

  return <section className="panel research-preparation-panel" aria-label="研究準備">
    <div className="panel-head"><div><div className="panel-kicker">P29 / DATASET SELECTION & MANIFEST</div><h3>研究資料準備</h3></div><span className="source-badge">{snapshots.length} snapshots</span></div>
    <div className={`readiness-banner ${readiness?.ready_for_snapshot ? 'is-ready' : 'is-blocked'}`}><div><div className="panel-kicker">P25 / DATASET READINESS</div><strong>{readiness?.ready_for_snapshot ? '資料集可進入 snapshot 準備' : '資料集等待 readiness'}</strong><small>{readiness?.source ?? '等待 API'} · scope {readiness?.scope ?? '—'}</small></div><span>{readiness?.ready_for_snapshot ? 'READY' : 'BLOCKED'}</span></div>
    {readiness?.blocked_reasons.length ? <div className="readiness-reasons">{readiness.blocked_reasons.map((reason) => <div key={reason.code}><strong>{reason.label}</strong><small>{reason.detail}</small></div>)}</div> : <div className="readiness-clear">沒有待處理的收件或 QC 阻擋條件。</div>}
    <div className="prep-grid">
      <div className="prep-column">
        <div className="prep-section-head"><strong>1. 選擇研究資料集</strong><span>{eligibleImports.length} QC_PASS</span></div>
        {eligibleImports.length ? <div className="prep-import-list">{eligibleImports.slice(0, 20).map((item) => <label className="prep-import-row" key={item.id}><input type="checkbox" value={item.id} checked={selectedImportIds.includes(item.id)} disabled={loading} onChange={() => toggleImport(item.id)} /><span><strong>{item.filename ?? item.id}</strong><small>{item.id} · {Object.entries(item.qc_summary_json ?? {}).map(([key, value]) => `${key} ${value}`).join(' · ')}</small></span><ImportStatus status={item.status} /></label>)}</div> : <div className="empty">目前沒有可凍結的 QC_PASS 批次。</div>}
        <label className="prep-field">Snapshot 名稱<input id="snapshot-name" value={snapshotName} disabled={!canFreeze || loading} onChange={(event) => setSnapshotName(event.target.value)} /></label>
        <label className="prep-field">獨立核准備註<textarea id="snapshot-note" value={approvalNote} disabled={!canFreeze || loading} minLength={10} rows={2} onChange={(event) => setApprovalNote(event.target.value)} /></label>
        <div className="selection-actions"><button className="button-outline" disabled={loading || selectedImportIds.length === 0} onClick={() => void validateSelection()}>檢查選取資料集</button><button className="button-secondary" disabled={!canFreeze || loading || !previewMatches || !selectionPreview?.ready_for_freeze || selectedImportIds.length === 0 || approvalNote.trim().length < 10} onClick={() => void freeze()}>{loading ? '處理中…' : '建立 FROZEN snapshot'}</button></div>
        {!canFreeze && <div className="permission-lock">目前角色沒有 freeze 權限；仍可檢查選取資料集與查看追溯證據。</div>}
        {canFreeze && selectedImportIds.length > 0 && !previewMatches && <div className="selection-hint">資料集選取已變更，請重新執行 manifest 驗證後才能凍結。</div>}
        {selectionPreview && <div className={`selection-preview ${selectionPreview.ready_for_freeze ? 'is-ready' : 'is-blocked'}`} aria-label="snapshot manifest 驗證結果"><div className="selection-preview-head"><div><div className="panel-kicker">P29 / VALIDATED SELECTION</div><strong>{selectionPreview.ready_for_freeze ? '可建立 snapshot' : '選取資料集被阻擋'}</strong></div><span>{selectionPreview.ready_for_freeze ? 'READY' : 'BLOCKED'}</span></div><div className="selection-check-list">{selectionPreview.checks.map((check) => <div key={check.code} className={check.status === 'PASS' ? 'is-pass' : 'is-blocked'}><span>{check.status === 'PASS' ? '✓' : '!'}</span><strong>{check.label}</strong><small>{check.detail}</small></div>)}</div><div className="selection-manifest"><span>MANIFEST SHA-256</span><code>{selectionPreview.manifest_sha256}</code><small>{selectionPreview.manifest.counts.imports} imports · {selectionPreview.manifest.counts.observations} observations · {selectionPreview.manifest.source_sha256.length} source hashes</small></div><div className="selection-source-list"><span>SOURCE ARTIFACTS</span>{selectionPreview.manifest.sources.map((source) => <div key={source.import_id}><strong>{source.filename ?? source.import_id}</strong><small>{source.import_id} · {source.sha256 ? `${source.sha256.slice(0, 18)}…` : 'hash unavailable'}</small></div>)}</div></div>}
      </div>
      <div className="prep-column">
        <div className="prep-section-head"><strong>2. 送入背景研究工作</strong><span>{canJobs ? 'jobs enabled' : 'read only'}</span></div>
        {snapshots.length ? <>
          <label className="prep-field">研究 snapshot<select id="job-snapshot" value={selectedSnapshotId} disabled={!canJobs || loading} onChange={(event) => setSelectedSnapshotId(event.target.value)}>{snapshots.map((snapshot) => <option value={snapshot.id} key={snapshot.id}>{snapshot.name} · {snapshot.id}</option>)}</select></label>
          <div className="snapshot-summary">{selectedSnapshot && <div><span>MANIFEST</span><strong>{selectedSnapshot.manifest_json.counts?.observations ?? 0} observations</strong><small>{selectedSnapshot.manifest_sha256}</small><small>created by {selectedSnapshot.created_by} · {selectedSnapshot.status}</small><button className="button-outline" disabled={loading || !selectedSnapshotId} onClick={() => void onVerifySnapshot(selectedSnapshotId)}>重新驗證 manifest</button></div>}</div>
          {snapshotVerification && verificationMatches && <div className={`snapshot-verification ${snapshotVerification.verification_status === 'PASS' ? 'is-pass' : 'is-blocked'}`} aria-label="snapshot manifest 完整性"><div className="snapshot-verification-head"><strong>已凍結 snapshot 完整性</strong><span>{snapshotVerification.verification_status}</span></div><div className="snapshot-verification-checks">{snapshotVerification.checks.map((check) => <div key={check.code}><span>{check.status === 'PASS' ? '✓' : '!'}</span><strong>{check.label}</strong><small>{check.detail}</small></div>)}</div><div className="snapshot-verification-hash"><span>RECOMPUTED SHA-256</span><code>{snapshotVerification.recomputed_manifest_sha256}</code></div><div className="snapshot-verification-sources"><span>SOURCE CHECKS</span><small>{snapshotVerification.source_rows.filter((source) => source.present && source.hash_match).length} / {snapshotVerification.source_rows.length} artifact hashes matched</small></div></div>}
          {snapshotVerification && !verificationMatches && <div className="selection-hint">已選擇另一個 snapshot，請重新執行完整性驗證。</div>}
          <label className="prep-field">研究工作類型<select id="job-type" value={jobType} disabled={!canJobs || loading} onChange={(event) => setJobType(event.target.value as JobType)}><option value="biostatistics">生物統計</option><option value="evolution">演變模型</option><option value="ml">機器學習</option></select></label><button className="button-primary" disabled={!canJobs || loading || !selectedSnapshotId} onClick={() => void createJob()}>送入背景研究工作</button>
        </> : <div className="empty">先建立 FROZEN snapshot，才可送入背景工作。</div>}
        {!canJobs && <div className="permission-lock">目前角色沒有 jobs 權限；可查看研究狀態。</div>}
        <div className="lock-note">背景工作由 worker 執行；此處顯示工作狀態與來源證據。</div>
      </div>
    </div>
  </section>
}

function JobLifecyclePanel({ lifecycle }: { lifecycle: JobLifecycleResponse | null }) {
  const events = lifecycle?.events ?? []
  return <section className="panel lifecycle-panel" aria-label="研究工作生命週期"><div className="panel-head"><div><div className="panel-kicker">P19 / JOB LIFECYCLE TRACE</div><h3>研究工作生命週期</h3></div><span className="source-badge">{lifecycle?.current_status ?? 'WAITING'}</span></div>{events.length ? <div className="lifecycle-list">{events.map((event) => <article className="lifecycle-row" key={event.id}><div className={`lifecycle-marker lifecycle-${event.state.toLowerCase()}`} aria-hidden="true" /><div className="lifecycle-copy"><div className="lifecycle-top"><strong>{event.action}</strong><span className={`state-chip state-${event.state.toLowerCase()}`}>{event.state}</span></div><div className="lifecycle-meta"><span>{event.actor_role} · {event.actor_id}</span><span>{formatDate(event.created_at)}</span><code>{event.event_hash.slice(0, 16)}…</code></div>{event.reason && <p>{event.reason}</p>}</div></article>)}</div> : <div className="empty lifecycle-empty">目前尚無研究工作稽核事件。</div>}<div className="lock-note lifecycle-note">來源：{lifecycle?.source ?? 'job-scoped append-only audit trail'} · {events.length} events · release state: LOCKED。</div></section>
}

const lifecycleActionLabels: Record<string, string> = {
  ANALYSIS_JOB_CREATED: '研究工作建立',
  ANALYSIS_JOB_DISPATCHED: '送入背景工作',
  ANALYSIS_JOB_DISPATCH_FAILED: '背景工作送出失敗',
  ANALYSIS_JOB_RUNNING: 'worker 開始執行',
  ANALYSIS_JOB_RETRY_REQUESTED: '要求重試',
  ANALYSIS_JOB_RETRY_SCHEDULED: '排定重試',
  ANALYSIS_JOB_RETRY_EXHAUSTED: '重試次數用盡',
  ANALYSIS_JOB_DUPLICATE_DELIVERY_IGNORED: '忽略重複投遞',
  ANALYSIS_JOB_BLOCKED_MANIFEST_INTEGRITY: 'manifest 完整性阻擋',
  ANALYSIS_JOB_BLOCKED_WORKER_MANIFEST_INTEGRITY: 'worker 二次驗證阻擋',
  ANALYSIS_JOB_SUCCEEDED: '研究輸出完成',
  ANALYSIS_JOB_FAILED: '研究工作失敗',
  ANALYSIS_JOB_WATCHDOG_FAILED: 'heartbeat 逾時失敗',
  ANALYSIS_JOB_DEAD_LETTERED: '移入失敗隔離區',
  ANALYSIS_JOB_RECONCILED: '完成失敗任務 reconciliation',
}
const lifecycleStateLabels: Record<string, string> = { QUEUED: '排隊中', RUNNING: '執行中', SUCCEEDED: '已完成', FAILED: '失敗' }

function formatElapsed(start?: string | null, end?: string | null): string {
  if (!start || !end) return '—'
  const seconds = Math.max(0, Math.round((new Date(end).getTime() - new Date(start).getTime()) / 1000))
  if (seconds < 60) return `${seconds} 秒`
  const minutes = Math.floor(seconds / 60)
  const remainder = seconds % 60
  if (minutes < 60) return `${minutes} 分 ${remainder} 秒`
  return `${Math.floor(minutes / 60)} 小時 ${minutes % 60} 分`
}

function ResearchExecutionTimeline({ job, detail, lifecycle, research, loading, onRefresh }: { job: ResearchJob | undefined; detail: ResearchJobDetail | null; lifecycle: JobLifecycleResponse | null; research: ResearchResult | null; loading: boolean; onRefresh: () => void }) {
  const events = lifecycle?.events ?? []
  const lastEvent = events.at(-1)
  const endTime = lastEvent?.created_at ?? job?.heartbeat_at ?? job?.created_at
  const metadata = (event: LifecycleEvent) => Object.entries(event.metadata_json ?? {}).filter(([, value]) => value !== null && value !== undefined && value !== '')
  return <section className="panel execution-timeline-panel lifecycle-panel" id="execution-timeline" aria-label="分析執行時間線">
    <div className="panel-head execution-timeline-head"><div><div className="panel-kicker">P41 / ANALYSIS EXECUTION TIMELINE · 研究工作生命週期</div><h3>分析執行時間線</h3><p className="execution-timeline-intro">從工作建立到輸出驗證，依序呈現 API 保存的執行事件與責任角色。</p></div><div className="execution-timeline-actions"><span className={`state-chip state-${(job?.status ?? 'WAITING').toLowerCase()}`}>{lifecycleStateLabels[job?.status ?? ''] ?? job?.status ?? '等待工作'}</span><button className="button-outline" onClick={onRefresh} disabled={loading}>{loading ? '讀取中…' : '重新整理'}</button></div></div>
    {job ? <>
      <div className="execution-detail-head"><div className="execution-job-title"><span>目前研究工作</span><strong>{job.id}</strong><small>{jobTypeLabels[job.job_type] ?? job.job_type} · snapshot {job.snapshot_id ?? '—'}</small></div><div className="execution-release"><span>RELEASE STATE</span><strong>LOCKED</strong><small>{research?.origin ?? 'SYNTHETIC_ONLY'}</small></div></div>
      <div className="execution-fact-grid"><div><span>背景 worker</span><strong>{detail?.worker ?? '讀取中'}</strong></div><div><span>建立時間</span><strong>{formatDate(job.created_at)}</strong></div><div><span>首次 claim</span><strong>{formatDate(job.claimed_at)}</strong></div><div><span>目前 heartbeat</span><strong>{formatDate(job.heartbeat_at)}</strong></div><div><span>事件數</span><strong>{events.length}</strong></div><div><span>目前耗時</span><strong>{formatElapsed(job.created_at, endTime)}</strong></div></div>
      {events.length ? <ol className="execution-timeline-list">{events.map((event, index) => { const eventMetadata = metadata(event); return <li className={`execution-event execution-event-${event.state.toLowerCase()}`} key={event.id}><div className="execution-event-marker"><span>{String(index + 1).padStart(2, '0')}</span></div><div className="execution-event-body"><div className="execution-event-top"><strong>{lifecycleActionLabels[event.action] ?? event.action}</strong><span className={`state-chip state-${event.state.toLowerCase()}`}>{lifecycleStateLabels[event.state] ?? event.state}</span></div><div className="execution-event-meta"><span>{event.actor_role} · {event.actor_id}</span><span>{formatDate(event.created_at)}</span><code className="execution-event-action">{event.action}</code><code>{event.event_hash.slice(0, 16)}…</code></div>{event.reason && <p>{event.reason}</p>}{eventMetadata.length > 0 && <details className="execution-event-metadata"><summary>查看事件欄位</summary><div>{eventMetadata.map(([key, value]) => <span key={key}><b>{key}</b> {typeof value === 'object' ? JSON.stringify(value) : String(value)}</span>)}</div></details>}</div></li>})}</ol> : <div className="empty execution-timeline-empty">目前尚無此研究工作的執行事件；事件會由 API 稽核歷程產生。</div>}
    </> : <div className="empty execution-timeline-empty">先從研究工作目錄選取一筆工作，這裡會顯示其執行詳情。</div>}
    <div className="lock-note execution-timeline-note">來源：{lifecycle?.source ?? 'job-scoped append-only audit trail'} · scope {lifecycle?.scope ?? 'project'} · 結果狀態：LOCKED。</div>
  </section>
}

function ResearchComparisonPanel({ jobs, comparison, loading, onCompare }: { jobs: ResearchJob[]; comparison: ResearchComparison | null; loading: boolean; onCompare: (jobIds: string[]) => Promise<void> }) {
  const eligible = jobs.filter((job) => job.status === 'SUCCEEDED')
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  useEffect(() => {
    const eligibleIds = eligible.map((job) => job.id)
    setSelectedIds((current) => {
      const retained = current.filter((id) => eligibleIds.includes(id))
      return retained.length ? retained : eligibleIds.slice(0, 2)
    })
  }, [jobs])
  const toggle = (jobId: string) => setSelectedIds((current) => current.includes(jobId) ? current.filter((id) => id !== jobId) : [...current, jobId])
  const metrics = comparison?.metrics ?? []
  return <section className="panel comparison-panel" aria-label="研究工作比較"><div className="panel-head"><div><div className="panel-kicker">P20 / VERIFIED RUN COMPARISON</div><h3>研究工作比較</h3></div><span className="source-badge">{comparison?.runs.length ?? 0} runs</span></div><div className="comparison-controls"><div className="comparison-job-list">{eligible.length ? eligible.slice(0, 8).map((job) => <label key={job.id} className="comparison-job"><input type="checkbox" checked={selectedIds.includes(job.id)} onChange={() => toggle(job.id)} disabled={loading} /><span><strong>{job.id}</strong><small>{job.job_type} · {formatDate(job.created_at)}</small></span></label>) : <span className="muted">尚無已驗證研究工作可比較。</span>}</div><button className="button-secondary" disabled={loading || selectedIds.length === 0} onClick={() => void onCompare(selectedIds)}>{loading ? '比較中…' : '更新比較'}</button></div>{comparison?.runs.length ? <><div className="comparison-chart-wrap"><Plot data={comparison.figure.data} layout={{ ...comparison.figure.layout, autosize: true, height: 330, paper_bgcolor: 'transparent', plot_bgcolor: 'transparent', font: { color: '#54756d', size: 10 } }} config={{ responsive: true, displaylogo: false }} useResizeHandler style={{ width: '100%', height: '100%' }} /></div><div className="comparison-table-wrap"><table><thead><tr><th>job</th><th>type</th><th>metrics</th><th>model cards</th><th>verify</th></tr></thead><tbody>{comparison.runs.map((run) => <tr key={run.job_id}><td>{run.job_id}</td><td>{run.job_type}</td><td>{run.metrics_count}</td><td>{run.model_card_count}</td><td><span className={`state-chip state-${run.verification_status.toLowerCase()}`}>{run.verification_status}</span></td></tr>)}</tbody></table></div><div className="table-note">{metrics.length} metric rows來自已驗證研究工作；圖表與表格由 API 回傳。</div></> : <div className="empty comparison-empty">選擇已驗證研究工作後，這裡會顯示 API 產生的比較圖與指標摘要。</div>}<div className="lock-note comparison-note">來源與 scope：{comparison?.source ?? 'verified research output / metrics.csv'} · {comparison?.scope ?? 'project'} · LOCKED。</div></section>
}

const jobTypeLabels: Record<string, string> = { biostatistics: '生物統計', evolution: '演變模型', ml: '機器學習' }

function ResearchJobBrowserPanel({ jobs, selectedJobId, loading, onSelectJob }: { jobs: ResearchJob[]; selectedJobId: string | null; loading: boolean; onSelectJob: (job: ResearchJob) => Promise<void> }) {
  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState('ALL')
  const normalizedQuery = query.trim().toLowerCase()
  const visibleJobs = jobs.filter((job) => {
    const matchesStatus = statusFilter === 'ALL' || job.status === statusFilter
    const haystack = `${job.id} ${job.snapshot_id ?? ''} ${job.job_type}`.toLowerCase()
    return matchesStatus && (!normalizedQuery || haystack.includes(normalizedQuery))
  })
  const statusCounts = jobs.reduce<Record<string, number>>((result, job) => { result[job.status] = (result[job.status] ?? 0) + 1; return result }, {})
  return <section className="panel job-browser-panel" id="job-browser" aria-label="研究工作目錄">
    <div className="panel-head"><div><div className="panel-kicker">P40 / RESEARCH JOB DIRECTORY</div><h3>研究工作目錄</h3><p className="job-browser-intro">搜尋並切換目前專案內的研究工作；選取後會同步更新結果、驗證、來源與發布閘門。</p></div><span className="source-badge">{jobs.length} jobs</span></div>
    <div className="job-browser-summary"><div><span>全部</span><strong>{jobs.length}</strong></div><div><span>已完成</span><strong>{statusCounts.SUCCEEDED ?? 0}</strong></div><div><span>執行中</span><strong>{statusCounts.RUNNING ?? 0}</strong></div><div><span>失敗</span><strong>{statusCounts.FAILED ?? 0}</strong></div></div>
    <div className="job-browser-controls"><label><span>搜尋研究工作</span><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="job ID、snapshot 或研究類型" aria-label="搜尋研究工作" /></label><label><span>工作狀態</span><select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} aria-label="篩選研究工作狀態"><option value="ALL">全部狀態</option><option value="SUCCEEDED">已完成</option><option value="RUNNING">執行中</option><option value="QUEUED">排隊中</option><option value="FAILED">失敗</option></select></label></div>
    {visibleJobs.length ? <div className="job-browser-list">{visibleJobs.map((job, index) => <button type="button" className={`job-browser-row ${selectedJobId === job.id ? 'is-selected' : ''}`} key={job.id} onClick={() => void onSelectJob(job)} disabled={loading} aria-pressed={selectedJobId === job.id} aria-label={`查看研究工作 ${job.id}`}><span className="job-browser-index">{String(index + 1).padStart(2, '0')}</span><span className="job-browser-copy"><span className="job-browser-title"><strong>{job.id}</strong><span className={`state-chip state-${job.status.toLowerCase()}`}>{job.status}</span></span><span className="job-browser-meta"><span>{jobTypeLabels[job.job_type] ?? job.job_type}</span><span>snapshot {job.snapshot_id ?? '—'}</span><span>{formatDate(job.created_at)}</span></span></span><span className="job-browser-arrow">{selectedJobId === job.id ? '目前查看' : '查看 →'}</span></button>)}</div> : <div className="empty job-browser-empty">{jobs.length ? '找不到符合條件的研究工作。' : '目前尚無研究工作；完成 snapshot 驗證後即可建立。'}</div>}
    <div className="lock-note job-browser-note">清單來源：API project scope · 研究輸出仍維持 LOCKED。</div>
  </section>
}

function ReproducibilityPanel({ provenance }: { provenance: ResearchProvenance | null }) {
  const snapshot = provenance?.snapshot
  const output = provenance?.output
  return <section className="panel reproducibility-panel" aria-label="研究來源與可重現性"><div className="panel-head"><div><div className="panel-kicker">P21 / REPRODUCIBILITY DOSSIER</div><h3>研究來源與可重現性</h3></div><span className="source-badge">{output?.verification_status ?? 'WAITING'}</span></div>{provenance ? <><div className="reproducibility-grid"><div><span>SNAPSHOT</span><strong>{snapshot?.id}</strong><small>{snapshot?.name} · {snapshot?.status}</small></div><div><span>MANIFEST SHA-256</span><strong>{snapshot?.manifest_sha256}</strong><small>{snapshot?.observation_count ?? 0} observations · {snapshot?.import_ids.length ?? 0} imports</small></div><div><span>ENGINE</span><strong>{output?.engine_entrypoint ?? '—'}</strong><small>{output?.artifact_root ?? 'artifact root unavailable'}</small></div><div><span>RESEARCH OUTPUT</span><strong>{output?.metrics_count ?? 0} metrics · {output?.model_card_count ?? 0} model cards</strong><small>{output?.origin} · {output?.verification_status}</small></div><div><span>LIFECYCLE</span><strong>{provenance.lifecycle.event_count} audit events</strong><small>{provenance.lifecycle.events.at(-1)?.action ?? 'no lifecycle event'}</small></div><div><span>PI REVIEW</span><strong>{provenance.reviews.at(-1)?.decision ?? 'PENDING'}</strong><small>{provenance.reviews.at(-1) ? `${provenance.reviews.at(-1)?.reviewer_role} · ${formatDate(provenance.reviews.at(-1)?.created_at)}` : 'no decision recorded'}</small></div></div><div className="reproducibility-sources"><div className="panel-kicker">SOURCE ARTIFACT INDEX</div>{provenance.sources.length ? <div className="reproducibility-source-list">{provenance.sources.map((source) => <div className="reproducibility-source" key={source.import_id}><strong>{source.filename ?? source.artifact_id}</strong><span>{source.status} · {source.mapping_version}</span><code>{source.sha256 ? `${source.sha256.slice(0, 18)}…` : 'hash unavailable'}</code></div>)}</div> : <div className="empty">此 snapshot 沒有可列出的 source artifact。</div>}</div></> : <div className="empty reproducibility-empty">完成已驗證研究工作後，這裡會顯示 snapshot、來源檔案、引擎與驗證鏈。</div>}<div className="lock-note reproducibility-note">來源與 scope：{provenance?.source ?? 'snapshot manifest + source artifact index + verified research output'} · {provenance?.scope ?? 'project'} · LOCKED。</div></section>
}

function ResearchDossierPanel({ research, job, detail, lifecycle, provenance, downloadAudit, onDownload }: { research: ResearchResult; job?: ResearchJob; detail: ResearchJobDetail | null; lifecycle: JobLifecycleResponse | null; provenance: ResearchProvenance | null; downloadAudit: DownloadAuditResponse | null; onDownload: (format: 'csv' | 'pdf' | 'json') => Promise<void> }) {
  const report = research.report ?? {}
  const events = lifecycle?.events ?? []
  const firstEvent = events[0]
  const lastEvent = events.at(-1)
  const verificationStatus = formatGateValue(research.verification.status ?? research.verification.verification_status ?? 'PASS')
  const summaryRows: Array<[string, unknown]> = [
    ['trajectory status', report.trajectory_status],
    ['field windows', report.field_windows],
    ['trajectory eligible', report.trajectory_eligible],
    ['model comparisons', report.model_comparisons],
    ['lab validation tanks', report.lab_validation_tanks],
    ['worker elapsed', typeof report.elapsed_seconds === 'number' ? `${formatNumber(report.elapsed_seconds, 1)} s` : '—'],
  ]
  return <section className="panel research-dossier-panel" id="research-dossier" aria-label="研究結果 dossier">
    <div className="dossier-head"><div><div className="panel-kicker">P42 / RESEARCH DOSSIER</div><h3>研究結果 dossier</h3><p>把研究輸出、驗證狀態、執行事件與來源索引整理成一份可下載紀錄。</p></div><div className="dossier-downloads"><button className="button-primary" onClick={() => void onDownload('pdf')}>下載 PDF dossier</button><button className="button-secondary" onClick={() => void onDownload('json')}>下載 JSON dossier</button><button className="button-outline" onClick={() => void onDownload('csv')}>下載指標 CSV</button></div></div>
    <div className="dossier-statusbar"><span className="dossier-lock-badge">LOCKED</span><span>{research.origin}</span><span>verification · {verificationStatus}</span><span>source · API verified output</span></div>
    <div className="dossier-fact-grid"><div><span>研究工作</span><strong>{research.job_id}</strong><small>{jobTypeLabels[job?.job_type ?? ''] ?? job?.job_type ?? '—'}</small></div><div><span>snapshot</span><strong>{job?.snapshot_id ?? provenance?.snapshot.id ?? '—'}</strong><small>{provenance?.snapshot.name ?? '目前選取版本'}</small></div><div><span>研究引擎</span><strong>{research.engine_entrypoint}</strong><small>{research.artifact_root}</small></div><div><span>執行 worker</span><strong>{detail?.worker ?? '—'}</strong><small>{detail?.research_result_available ? 'result available' : 'result pending'}</small></div></div>
    <div className="dossier-content-grid"><article className="dossier-section"><div className="dossier-section-head"><div><div className="panel-kicker">RESULT SUMMARY</div><h4>研究結果摘要</h4></div><span className="source-badge">{research.metrics.length} metrics · {research.model_cards.length} cards</span></div><div className="dossier-summary-list">{summaryRows.map(([label, value]) => <div key={label}><span>{label}</span><strong>{formatGateValue(value)}</strong></div>)}</div><div className="dossier-section-note">結果來自目前 snapshot 的已驗證研究輸出；圖表、模型卡與完整指標仍可在研究頁查看。</div></article><article className="dossier-section"><div className="dossier-section-head"><div><div className="panel-kicker">RUN EVIDENCE</div><h4>執行證據摘要</h4></div><span className="source-badge">{events.length} events</span></div><div className="dossier-evidence-list"><div><span>開始事件</span><strong>{firstEvent ? lifecycleActionLabels[firstEvent.action] ?? firstEvent.action : '—'}</strong><small>{formatDate(firstEvent?.created_at)}</small></div><div><span>最後事件</span><strong>{lastEvent ? lifecycleActionLabels[lastEvent.action] ?? lastEvent.action : '—'}</strong><small>{formatDate(lastEvent?.created_at)}</small></div><div><span>manifest</span><strong>{provenance?.snapshot.manifest_sha256 ? `${provenance.snapshot.manifest_sha256.slice(0, 18)}…` : '—'}</strong><small>snapshot manifest SHA-256</small></div><div><span>來源檔案</span><strong>{provenance?.sources.length ?? 0} artifacts</strong><small>{provenance?.scope ?? 'project'} scope</small></div></div></article></div>
    <div className="dossier-event-index"><div className="dossier-section-head"><div><div className="panel-kicker">EVENT INDEX</div><h4>研究執行事件</h4></div><span className="source-badge">{events.length ? `last ${Math.min(events.length, 6)}` : 'none'}</span></div>{events.length ? <div className="dossier-event-list">{events.slice(-6).map((event) => <div className="dossier-event-row" key={event.id}><span className={`dossier-event-state state-${event.state.toLowerCase()}`}>{event.state}</span><div><strong>{lifecycleActionLabels[event.action] ?? event.action}</strong><small>{event.actor_role} · {formatDate(event.created_at)}</small></div><code>{event.event_hash.slice(0, 16)}…</code></div>)}</div> : <div className="empty">目前沒有可列出的執行事件。</div>}</div>
    <div className="dossier-download-audit"><div className="dossier-section-head"><div><div className="panel-kicker">DOWNLOAD AUDIT</div><h4>dossier 下載歷程</h4></div><span className="source-badge">{downloadAudit?.events.length ?? 0} downloads</span></div>{downloadAudit?.events.length ? <div className="download-audit-list">{downloadAudit.events.map((event) => <div className="download-audit-row" key={event.id}><span className="download-format">{event.format}</span><div><strong>{event.actor_role} · {event.actor_id}</strong><small>{formatDate(event.created_at)}</small></div><code>{event.event_hash.slice(0, 16)}…</code></div>)}</div> : <div className="empty">完成一次 dossier 下載後，這裡會顯示角色、格式、時間與事件雜湊。</div>}<div className="lock-note">來源：{downloadAudit?.source ?? 'analysis job export audit trail'} · 只顯示目前 project scope。</div></div>
    <div className="dossier-footer"><span>來源：{provenance?.source ?? lifecycle?.source ?? 'verified research output + execution evidence'}</span><span>release state · LOCKED</span></div>
  </section>
}

function ResearchSectionNav() {
  return <nav className="research-section-nav" aria-label="研究工作內容"><a href="#demo-catalog">資料集目錄</a><a href="#job-browser">工作清單</a><a href="#run-detail">執行詳情</a><a href="#research-result">結果摘要</a><a href="#research-dossier">研究 dossier</a><a href="#revision-comparison">版本比較</a><a href="#model-card">模型卡</a><a href="#provenance">來源追溯</a><a href="#release-gate">發布閘門</a></nav>
}

function DemoSpeciesExplorer({ catalog, selectedId, onSelect, onDownload, onStartIntake, canImport, loading }: { catalog: DemoCatalog | null; selectedId: string; onSelect: (id: string) => void; onDownload: (id: string) => Promise<void>; onStartIntake: (id: string) => Promise<void>; canImport: boolean; loading: boolean }) {
  const selected = catalog?.species.find((item) => item.id === selectedId) ?? catalog?.species[0]
  return <section className="demo-species-explorer" id="demo-catalog" aria-label="合成物種資料集目錄">
    <div className="demo-catalog-head"><div><div className="kicker">物種資料集</div><h3>選擇資料集開始研究</h3><p>選取物種後查看資料摘要與時間序列，並直接送入資料收件。</p></div><div className="demo-lock-badge"><span className="status-dot" />本機測試資料<br /><small>研究結果鎖定</small></div></div>
    {catalog && selected ? <div className="demo-catalog-layout">
      <div className="demo-species-list" role="list" aria-label="物種資料集">
        {catalog.species.map((item) => <button className={`demo-species-choice ${item.id === selected.id ? 'is-selected' : ''}`} key={item.id} onClick={() => onSelect(item.id)} aria-pressed={item.id === selected.id}>
          <span className={`demo-species-icon ${item.accent}`}>{item.common_name.slice(0, 1)}</span><span className="demo-species-choice-copy"><strong>{item.common_name}</strong><small>{item.scientific_name}</small><em>{item.culture_system}</em></span><span className="demo-species-arrow">↗</span>
        </button>)}
      </div>
      <div className="demo-species-detail">
        <div className="demo-detail-top"><div><span className="demo-group-label">{selected.group} · {selected.culture_system}</span><h4>{selected.common_name}</h4><span className="demo-scientific-name">{selected.scientific_name}</span><p>{selected.description}</p></div><div className="demo-detail-actions"><button className="button-primary" disabled={!canImport || loading} onClick={() => void onStartIntake(selected.id)}>{loading ? '送入中…' : '送入資料收件'}</button><button className="button-outline" disabled={loading} onClick={() => void onDownload(selected.id)}>下載 CSV</button></div></div>
        <div className="demo-stat-row"><div><span>觀測資料</span><strong>{selected.dataset.observations}</strong><small>rows</small></div><div><span>QC PASS</span><strong>{selected.dataset.qc_pass}</strong><small>{(selected.dataset.qc_rate * 100).toFixed(1)}%</small></div><div><span>資料批次</span><strong>{selected.dataset.batches}</strong><small>{selected.dataset.ponds} 個養殖單元</small></div><div><span>涵蓋天數</span><strong>{selected.dataset.coverage_days}</strong><small>合成時間序列</small></div></div>
        <div className="demo-chart-wrap"><Plot data={selected.figure.data} layout={{ ...selected.figure.layout, autosize: true, height: 300, paper_bgcolor: 'transparent', plot_bgcolor: 'transparent', font: { color: '#54756d', size: 10 } }} config={{ responsive: true, displaylogo: false }} useResizeHandler style={{ width: '100%', height: '100%' }} /></div>
        <div className="demo-detail-foot"><span>核心變項：{selected.variables.map((item) => `${item.label} · ${item.unit}`).join(' / ')}</span><code>{selected.id} · {catalog.schema_version}</code></div>
      </div>
    </div> : <div className="demo-catalog-empty">正在載入合成物種資料集…</div>}
    {!canImport && <div className="permission-lock demo-catalog-permission">目前角色沒有資料收件權限；可查看物種資料與圖表。</div>}
    <div className="lock-note demo-catalog-note">來源：{catalog?.source ?? 'synthetic species demo catalog'} · scope {catalog?.scope ?? 'project'} · 數值由 API 產生。</div>
  </section>
}

function SpeciesResearchFlow({ catalog, selectedId, flow, imports, snapshots, jobs, research, selectionPreview, canImport, canFreeze, canJobs, loading, userId, onStartIntake, onSubmitIntake, onValidate, onFreeze, onCreateJob, onFlowUpdate, onRefresh }: { catalog: DemoCatalog | null; selectedId: string; flow: DemoFlow | null; imports: ImportBatch[]; snapshots: SnapshotItem[]; jobs: ResearchJob[]; research: ResearchResult | null; selectionPreview: SnapshotSelectionPreview | null; canImport: boolean; canFreeze: boolean; canJobs: boolean; loading: boolean; userId: string; onStartIntake: (id: string) => Promise<void>; onSubmitIntake: () => Promise<void>; onValidate: (importIds: string[]) => Promise<SnapshotSelectionPreview | null>; onFreeze: (payload: FreezePayload) => Promise<SnapshotItem | null>; onCreateJob: (payload: AnalysisJobPayload) => Promise<ResearchJob | null>; onFlowUpdate: (update: Partial<DemoFlow>) => void; onRefresh: () => void }) {
  const selected = catalog?.species.find((item) => item.id === selectedId) ?? catalog?.species[0]
  const existingImport = selected ? imports.filter((item) => (item.filename ?? '') === `${selected.id}-synthetic-demo.csv`).sort((left, right) => {
    const rank: Record<string, number> = { QC_PASS: 4, QC_REVIEW: 3, PREFLIGHTED: 2, QC_REJECT: 1 }
    return (rank[right.status] ?? 0) - (rank[left.status] ?? 0) || right.created_at.localeCompare(left.created_at)
  })[0] : undefined
  const activeFlow = flow?.speciesId === selected?.id ? flow : null
  const importId = activeFlow?.importId ?? existingImport?.id
  const activeImport = imports.find((item) => item.id === importId)
  const importStatus = activeImport?.status ?? activeFlow?.importStatus
  const selectedSnapshot = snapshots.find((item) => item.id === activeFlow?.snapshotId) ?? snapshots.find((item) => Boolean(importId && item.manifest_json.import_ids?.includes(importId)))
  const selectedJob = jobs.find((item) => item.id === activeFlow?.jobId) ?? jobs.find((item) => item.snapshot_id === selectedSnapshot?.id)
  const resultReady = Boolean(selectedJob && research?.job_id === selectedJob.id && research.status === 'SUCCEEDED')
  const [jobType, setJobType] = useState<JobType>('biostatistics')
  const [manifestReady, setManifestReady] = useState(false)
  const intakeReady = Boolean(importId && ['QC_PASS', 'QC_REVIEW', 'QC_REJECT'].includes(importStatus ?? ''))
  const uploaderMustHandoff = Boolean(activeImport?.created_by && activeImport.created_by === userId && !selectedSnapshot)

  useEffect(() => { setManifestReady(false) }, [importId, selected?.id])

  if (!selected) return null

  const validate = async () => {
    if (!importId) return
    const result = await onValidate([importId])
    setManifestReady(Boolean(result?.ready_for_freeze))
  }

  const freeze = async () => {
    if (!importId || !manifestReady || uploaderMustHandoff) return
    const snapshot = await onFreeze({ import_ids: [importId], name: `P38 ${selected.common_name} synthetic snapshot`, approval_note: `Independent review of the ${selected.common_name} synthetic dataset before local research execution.` })
    if (snapshot) onFlowUpdate({ speciesId: selected.id, snapshotId: snapshot.id })
  }

  const createJob = async () => {
    if (!selectedSnapshot) return
    const job = await onCreateJob({ snapshot_id: selectedSnapshot.id, job_type: jobType, idempotency_key: `p38-${selected.id}-${selectedSnapshot.id}-${jobType}`, parameters: { engine_mode: 'demo', stage: 'P38_SPECIES_DATASET_FLOW', species_id: selected.id, species_name: selected.common_name } })
    if (job) onFlowUpdate({ speciesId: selected.id, snapshotId: selectedSnapshot.id, jobId: job.id })
  }

  const stepClass = (complete: boolean, current: boolean) => `species-flow-step ${complete ? 'is-complete' : ''} ${current ? 'is-current' : ''}`
  return <section className="panel species-flow-panel" aria-label="物種資料研究流程">
    <div className="panel-head"><div><div className="panel-kicker">P38 / SPECIES DATASET FLOW</div><h3>{selected.common_name} 研究流程</h3></div><span className={`source-badge ${resultReady ? 'is-positive' : ''}`}>{resultReady ? 'RESULT READY' : 'IN PROGRESS'}</span></div>
    <div className="species-flow-context"><div><span>目前選定物種</span><strong>{selected.common_name} · {selected.scientific_name}</strong></div><div><span>資料來源</span><strong>SYNTHETIC_ONLY</strong></div><div><span>研究狀態</span><strong>LOCKED · 研究結果鎖定</strong></div></div>
    <div className="species-flow-steps">
      <article className={stepClass(true, !importId)}><span>01</span><div><strong>選定物種</strong><small>{selected.common_name} · {selected.dataset.observations} rows</small></div></article>
      <article className={stepClass(intakeReady, Boolean(importId && !intakeReady))}><span>02</span><div><strong>資料收件</strong><small>{importStatus ?? '尚未送入'}{activeImport?.filename ? ` · ${activeImport.filename}` : ''}</small></div></article>
      <article className={stepClass(Boolean(selectedSnapshot), Boolean(intakeReady && !selectedSnapshot))}><span>03</span><div><strong>Snapshot</strong><small>{selectedSnapshot ? `${selectedSnapshot.id} · ${selectedSnapshot.status}` : '等待 manifest 驗證'}</small></div></article>
      <article className={stepClass(Boolean(selectedJob), Boolean(selectedSnapshot && !selectedJob))}><span>04</span><div><strong>Analysis job</strong><small>{selectedJob ? `${selectedJob.id} · ${selectedJob.status}` : '等待送入背景工作'}</small></div></article>
      <article className={stepClass(resultReady, Boolean(selectedJob && !resultReady))}><span>05</span><div><strong>研究結果</strong><small>{resultReady ? 'Plotly、模型卡與驗證狀態已載入' : '等待獨立 worker 完成'}</small></div></article>
    </div>
    <div className="species-flow-actions">
      {!importId && <button className="button-primary" disabled={!canImport || loading} onClick={() => void onStartIntake(selected.id)}>開始收件流程</button>}
      {importId && !intakeReady && <button className="button-primary" disabled={!canImport || loading} onClick={() => void onSubmitIntake()}>確認提交 {selected.common_name} CSV</button>}
      {intakeReady && !selectedSnapshot && <button className="button-outline" disabled={loading} onClick={() => void validate()}>驗證 {selected.common_name} manifest</button>}
      {intakeReady && !selectedSnapshot && <button className="button-secondary" disabled={!canFreeze || loading || !manifestReady || uploaderMustHandoff} onClick={() => void freeze()}>建立 {selected.common_name} snapshot</button>}
      {selectedSnapshot && !selectedJob && <><label className="species-flow-job-type">研究引擎<select value={jobType} disabled={!canJobs || loading} onChange={(event) => setJobType(event.target.value as JobType)}><option value="biostatistics">生物統計</option><option value="evolution">演變模型</option><option value="ml">機器學習</option></select></label><button className="button-primary" disabled={!canJobs || loading} onClick={() => void createJob()}>建立 {selected.common_name} analysis job</button></>}
      {selectedJob && !resultReady && <button className="button-outline" disabled={loading} onClick={onRefresh}>重新整理研究狀態</button>}
    </div>
    {uploaderMustHandoff && <div className="permission-lock species-flow-handoff">此批次由目前帳號建立；依研究權限規則，需由不同的 PI／研究主持人或具核准權限帳號凍結 snapshot。</div>}
    {!canImport && !importId && <div className="permission-lock species-flow-handoff">目前角色可查看流程，但沒有資料收件權限。</div>}
    {intakeReady && !selectedSnapshot && !canFreeze && <div className="permission-lock species-flow-handoff">資料已收件；目前角色沒有 snapshot freeze 權限，請交由 PI／研究主持人完成 manifest 審查。</div>}
    {selectedSnapshot && !selectedJob && !canJobs && <div className="permission-lock species-flow-handoff">snapshot 已凍結；目前角色沒有建立 analysis job 的權限。</div>}
    <div className="species-flow-evidence"><span>目前證據</span><code>{activeImport?.id ?? importId ?? '尚無 import'}</code>{activeImport?.qc_summary_json && <small>{Object.entries(activeImport.qc_summary_json).map(([key, value]) => `${key} ${typeof value === 'object' ? JSON.stringify(value) : value}`).join(' · ')}</small>}{activeFlow?.sourceSha256 && <small>SHA-256 {activeFlow.sourceSha256.slice(0, 18)}…</small>}<span className="lock-note">來源、manifest 與研究輸出：API／資料庫。</span></div>
  </section>
}

function ResearchWorkspace({ jobs, selectedJobId, research, lifecycle, jobDetail, comparison, provenance, downloadAudit, readiness, selectionPreview, snapshotVerification, comparisonLoading, releaseGate, imports, snapshots, demoCatalog, selectedDemoId, demoFlow, canImport, canFreeze, canJobs, loading, userId, onRefresh, onSelectJob, onCompare, onValidateSelection, onVerifySnapshot, onSelectDemo, onDownloadDemo, onStartDemoIntake, onSubmitDemoIntake, onFlowUpdate, userRole, onReview, onDownload, onCreateRevision, onFreeze, onCreateJob }: { jobs: ResearchJob[]; selectedJobId: string | null; research: ResearchResult | null; lifecycle: JobLifecycleResponse | null; jobDetail: ResearchJobDetail | null; comparison: ResearchComparison | null; provenance: ResearchProvenance | null; downloadAudit: DownloadAuditResponse | null; readiness: ResearchReadiness | null; selectionPreview: SnapshotSelectionPreview | null; snapshotVerification: SnapshotManifestVerification | null; comparisonLoading: boolean; releaseGate: ReleaseGate | null; imports: ImportBatch[]; snapshots: SnapshotItem[]; demoCatalog: DemoCatalog | null; selectedDemoId: string; demoFlow: DemoFlow | null; canImport: boolean; canFreeze: boolean; canJobs: boolean; loading: boolean; userId: string; onRefresh: () => void; onSelectJob: (job: ResearchJob) => Promise<void>; onCompare: (jobIds: string[]) => Promise<void>; onValidateSelection: (importIds: string[]) => Promise<SnapshotSelectionPreview | null>; onVerifySnapshot: (snapshotId: string) => Promise<void>; onSelectDemo: (id: string) => void; onDownloadDemo: (id: string) => Promise<void>; onStartDemoIntake: (id: string) => Promise<void>; onSubmitDemoIntake: () => Promise<void>; onFlowUpdate: (update: Partial<DemoFlow>) => void; userRole: string; onReview: (decision: 'APPROVE' | 'RETURN', reason: string) => Promise<void>; onDownload: (format: 'csv' | 'pdf' | 'json') => Promise<void>; onCreateRevision: (reason: string) => Promise<void>; onFreeze: (payload: FreezePayload) => Promise<SnapshotItem | null>; onCreateJob: (payload: AnalysisJobPayload) => Promise<ResearchJob | null> }) {
  const selectedJob = jobs.find((job) => job.id === selectedJobId) ?? jobs[0]
  const verified = research?.status === 'SUCCEEDED'
  const report = research?.report ?? {}
  const verification = research?.verification ?? {}
  const metrics = research?.metrics ?? []

  return (
    <div className="research-workspace" data-enter>
      <section className="research-hero"><div><div className="kicker">研究工作</div><h2>研究結果與執行詳情</h2><p>在同一個畫面檢視資料集、背景工作、模型說明、驗證狀態與來源追溯。圖表與數值全部來自研究 API。</p></div><div className={`release-seal ${verified ? 'is-verified' : 'is-pending'}`}><span>RELEASE STATE</span><strong>{research?.scientific_release ? 'RELEASED' : 'LOCKED'}</strong><small>{research?.origin ?? '等待研究工作'}</small></div></section>
      <ResearchSectionNav />
      <DemoSpeciesExplorer catalog={demoCatalog} selectedId={selectedDemoId} onSelect={onSelectDemo} onDownload={onDownloadDemo} onStartIntake={onStartDemoIntake} canImport={canImport} loading={loading} />
      <SpeciesResearchFlow catalog={demoCatalog} selectedId={selectedDemoId} flow={demoFlow} imports={imports} snapshots={snapshots} jobs={jobs} research={research} selectionPreview={selectionPreview} canImport={canImport} canFreeze={canFreeze} canJobs={canJobs} loading={loading} userId={userId} onStartIntake={onStartDemoIntake} onSubmitIntake={onSubmitDemoIntake} onValidate={onValidateSelection} onFreeze={onFreeze} onCreateJob={onCreateJob} onFlowUpdate={onFlowUpdate} onRefresh={onRefresh} />
      <ResearchJobBrowserPanel jobs={jobs} selectedJobId={selectedJobId} loading={loading} onSelectJob={onSelectJob} />

      <section className="research-status-grid" id="run-detail" aria-label="研究工作狀態"><article className="panel research-status-panel"><div className="panel-head"><div><div className="panel-kicker">ANALYSIS RUN</div><h3>分析執行狀態</h3></div><button className="button-outline" onClick={onRefresh} disabled={loading}>{loading ? '讀取中…' : '重新整理'}</button></div>{selectedJob ? <div className="job-detail"><div className="job-line"><span>目前工作</span><strong>{selectedJob.id}</strong><span className={`state-chip state-${selectedJob.status.toLowerCase()}`}>{selectedJob.status}</span></div><div className="job-meta"><span>類型 <b>{jobTypeLabels[selectedJob.job_type] ?? selectedJob.job_type}</b></span><span>建立 <b>{formatDate(selectedJob.created_at)}</b></span><span>claim <b>{formatDate(selectedJob.claimed_at)}</b></span></div></div> : <div className="empty research-empty">尚無分析工作。先從已凍結 snapshot 建立工作，再由獨立背景程序執行。</div>}</article><article className="panel verification-panel"><div className="panel-kicker">驗證狀態</div><h3>{verified ? '輸出驗證已完成' : '等待可驗證輸出'}</h3><div className="verification-list"><div><span>DATABASE INTEGRITY</span><strong>{String(verification.database_integrity ?? '—')}</strong></div><div><span>RECONSTRUCTION ERROR</span><strong>{typeof verification.max_absolute_probability_reconstruction_error === 'number' ? verification.max_absolute_probability_reconstruction_error.toExponential(2) : '—'}</strong></div><div><span>CHECKED FILES</span><strong>{String(verification.checked_output_files ?? '—')}</strong></div></div></article></section>

      <ResearchPreparationPanel imports={imports} snapshots={snapshots} readiness={readiness} selectionPreview={selectionPreview} snapshotVerification={snapshotVerification} canFreeze={canFreeze} canJobs={canJobs} loading={loading} onValidateSelection={onValidateSelection} onVerifySnapshot={onVerifySnapshot} onFreeze={onFreeze} onCreateJob={onCreateJob} />

      <div id="run-lifecycle"><ResearchExecutionTimeline job={selectedJob} detail={jobDetail} lifecycle={lifecycle} research={research} loading={loading} onRefresh={onRefresh} /></div>

      <div id="run-comparison"><ResearchComparisonPanel jobs={jobs} comparison={comparison} loading={comparisonLoading} onCompare={onCompare} /></div>

      <div id="provenance"><ReproducibilityPanel provenance={provenance} /></div>

      {releaseGate && <div id="release-gate"><ReleaseGatePanel gate={releaseGate} /></div>}

    {verified && research ? <><section className="research-result-grid" id="research-result"><article className="panel research-chart-panel"><div className="panel-head"><div><div className="panel-kicker">研究結果圖表</div><h3>模型比較驗證圖</h3></div><span className="source-badge">{research.source}</span></div><div className="research-chart-wrap"><Plot data={research.figure.data} layout={{ ...research.figure.layout, autosize: true, height: 370, paper_bgcolor: 'transparent', plot_bgcolor: 'transparent', font: { color: '#54756d', size: 10 } }} config={{ responsive: true, displaylogo: false }} useResizeHandler style={{ width: '100%', height: '100%' }} /></div><div className="chart-foot"><span><i className="legend-line" /> API verified metrics</span><span>{metrics.length} verified metric rows</span></div></article><article className="panel research-summary-panel"><div className="panel-kicker">結果摘要</div><h3>研究輸出摘要</h3><div className="summary-grid"><div><span>trajectory status</span><strong>{String(report.trajectory_status ?? '—')}</strong></div><div><span>field windows</span><strong>{String(report.field_windows ?? '—')}</strong></div><div><span>trajectory eligible</span><strong>{String(report.trajectory_eligible ?? '—')}</strong></div><div><span>model comparisons</span><strong>{String(report.model_comparisons ?? '—')}</strong></div><div><span>lab validation tanks</span><strong>{String(report.lab_validation_tanks ?? '—')}</strong></div><div><span>worker elapsed</span><strong>{formatNumber(report.elapsed_seconds, 1)} s</strong></div></div><div className="lock-note">{research.artifact_root} · {research.engine_entrypoint}<br />source: verified research artifact · release state: LOCKED.</div></article></section><section className="model-output-grid" id="model-card"><article className="panel model-card-panel"><div className="panel-head"><div><div className="panel-kicker">MODEL CARDS</div><h3>模型卡與適用範圍</h3></div><span className="source-badge">{research.model_cards.length} cards</span></div><div className="model-card-list">{research.model_cards.map((card) => <div className="model-card" key={`${card.cohort}-${card.tier}`}><div className="model-card-top"><strong>{card.cohort}</strong><span>{card.tier}</span></div><div className="model-card-meta"><span>train n <b>{card.train_n ?? '—'}</b></span><span>C <b>{card.selected_C ?? '—'}</b></span><span>features <b>{card.feature_count ?? '—'}</b></span></div><small>{card.model_type ?? 'model type unavailable'} · {card.data_origin ?? research.origin}</small><div className="feature-strip">{(card.features ?? []).slice(0, 5).map((feature) => <span key={feature}>{feature}</span>)}{(card.features?.length ?? 0) > 5 && <span>+{(card.features?.length ?? 0) - 5}</span>}</div><div className="model-card-limits"><span>驗證狀態</span><strong>已完成輸出檢查</strong><small>適用範圍：目前 snapshot 與合成資料。</small></div></div>)}</div></article><article className="panel metric-table-panel"><div className="panel-head"><div><div className="panel-kicker">VALIDATION METRICS</div><h3>驗證指標</h3></div><span className="source-badge">SYNTHETIC_ONLY</span></div><div className="metric-table-wrap"><table><thead><tr><th>cohort</th><th>partition</th><th>Brier</th><th>AUC</th></tr></thead><tbody>{metrics.slice(0, 10).map((metric) => <tr key={`${metric.cohort}-${metric.partition}-${metric.tier}`}><td>{metric.cohort}<small>{metric.tier}</small></td><td>{metric.partition}</td><td>{formatNumber(metric.brier, 4)}</td><td>{formatNumber(metric.auc, 4)}</td></tr>)}</tbody></table></div><div className="table-note">顯示前 10 筆 API 回傳指標；完整 rows 已保留於研究 job result。</div></article></section><ResearchDossierPanel research={research} job={selectedJob} detail={jobDetail} lifecycle={lifecycle} provenance={provenance} downloadAudit={downloadAudit} onDownload={onDownload} /><DraftReviewPanel research={research} userRole={userRole} onReview={onReview} onDownload={onDownload} /><RevisionHistoryPanel research={research} userRole={userRole} onCreateRevision={onCreateRevision} /><RevisionComparisonPanel history={research.history ?? null} comparison={comparison} loading={comparisonLoading} onCompare={onCompare} /></> : <section className="panel research-empty-panel"><div className="empty-visual"><span>◎</span><div><h3>尚無已驗證研究輸出</h3><p>{selectedJob ? `目前選取工作為 ${selectedJob.status}；完成後重新整理即可讀取模型卡與 Plotly 結果。` : '先選取資料集並建立 analysis job，完成後這裡會顯示實際輸出。'}</p></div></div></section>}
    </div>
  )
}

function OverviewWorkspace({ dashboard, figure, variable, onVariableChange, canImport, userRole, file, onFileChange, preflight, busy, onPreflight, onSubmit, onIoT, onNavigate, research }: { dashboard: Dashboard | null; figure: FigurePayload | null; variable: string; onVariableChange: (value: string) => void; canImport: boolean; userRole: string; file: File | null; onFileChange: (file: File | null) => void; preflight: ImportResponse | null; busy: boolean; onPreflight: () => void; onSubmit: () => void; onIoT: () => void; onNavigate: (page: string) => void; research: ResearchResult | null }) {
  const imports = dashboard?.imports ?? []
  const latestImports = imports.slice(0, 5)
  const researchState = research?.status === 'SUCCEEDED' ? '已有研究草稿' : '等待研究工作'
  return <div className="overview-workspace" data-enter>
    <section className="workspace-hero">
      <div className="workspace-hero-copy"><div className="kicker">研究工作台</div><h2>研究資料工作台</h2><p>從資料收進來、品質檢查到研究輸出，依序完成每個步驟。所有資料都限定在目前專案範圍內。</p><div className="hero-actions"><button className="button-primary" title={canImport ? '前往資料收件' : '目前角色沒有寫入權限，將以唯讀模式查看'} onClick={() => onNavigate('資料收件')}>{canImport ? '開始收件' : '查看收件'} <span>↗</span></button><button className="button-quiet" title="查看目前品質狀態" onClick={() => onNavigate('品質管理')}>查看品質狀態</button></div></div>
      <div className="workspace-hero-meta"><div className="workspace-meta-label">目前專案</div><strong>SYNTHETIC-PROJECT</strong><span>本機測試資料</span><div className="release-lock"><span className="status-dot" />研究結果鎖定</div></div>
    </section>

    <section className="workflow-strip" aria-label="研究工作流程"><article className="workflow-card is-active"><div className="workflow-number">01</div><div><strong>收進資料</strong><p>上傳 CSV／Excel 或接收設備事件。</p></div><button className="text-button" onClick={() => onNavigate('資料收件')}>前往收件 →</button></article><article className="workflow-card"><div className="workflow-number">02</div><div><strong>檢查品質</strong><p>確認 QC 狀態、缺值與來源追溯。</p></div><button className="text-button" onClick={() => onNavigate('品質管理')}>查看品質 →</button></article><article className="workflow-card"><div className="workflow-number">03</div><div><strong>執行研究</strong><p>選取資料集、驗證 manifest，再交由背景工作執行。</p></div><button className="text-button" onClick={() => onNavigate('研究工作')}>進入研究 →</button></article></section>

    <section className="overview-metrics" aria-label="資料摘要"><div><span>觀測資料</span><strong>{dashboard?.counts.observations_total ?? '—'}</strong><small>目前專案可見筆數</small></div><div className="is-accent"><span>品質合格</span><strong>{dashboard?.counts.observations_qc_pass ?? '—'}</strong><small>可供圖表與研究選取</small></div><div><span>資料批次</span><strong>{imports.length}</strong><small>含人工與設備收件</small></div><div><span>研究狀態</span><strong>{researchState}</strong><small>結果仍受發布閘門管控</small></div></section>

    <section className="overview-layout"><article className="panel overview-chart-panel"><div className="panel-head"><div><div className="panel-kicker">品質合格資料</div><h3>觀測時間序列</h3></div><select value={variable} onChange={(event) => onVariableChange(event.target.value)} aria-label="選擇變項"><option value="salinity">鹽度 · g/kg</option><option value="do">溶氧 · mg/L</option><option value="temperature">水溫 · degC</option></select></div><div className="overview-chart-wrap">{figure ? <Plot data={figure.figure.data} layout={{ ...figure.figure.layout, autosize: true }} config={{ responsive: true, displaylogo: false }} useResizeHandler style={{ width: '100%', height: '100%' }} /> : <div className="empty">目前沒有合格觀測資料。</div>}</div><div className="chart-foot"><span><i className="legend-line" />只顯示 QC PASS</span><span>{figure?.points ?? 0} points</span></div></article><article className="panel overview-intake-panel"><div className="panel-kicker">快速收件</div><h3>先送一批資料</h3><p className="muted">選擇檔案後先檢查格式，確認預覽才會寫入資料庫。</p>{!canImport && <div className="permission-lock">角色 {userRole} 僅可查看資料，無法提交收件。</div>}<div className={`intake-block ${canImport ? '' : 'is-locked'}`}><label htmlFor="file">CSV／XLSX 檔案</label><input id="file" type="file" accept=".csv,.xlsx" disabled={!canImport} onChange={(event) => onFileChange(event.target.files?.[0] ?? null)} /><button className="button-secondary" disabled={!canImport || !file || busy} onClick={onPreflight}>{busy ? '處理中…' : '執行 Preflight'}</button>{preflight && <div className="preflight"><span className="check">✓</span><div><strong>{preflight.import.id}</strong><small>{preflight.preflight?.status ?? preflight.import.status}</small></div><button disabled={!canImport || busy} onClick={onSubmit}>確認提交</button></div>}</div><div className="overview-device-row"><div><strong>設備事件</strong><small>測試設備 SYN-DEVICE-001</small></div><button className="button-outline" disabled={!canImport || busy} onClick={onIoT}>送出 IoT 事件</button></div></article></section>

    <section className="overview-lower"><article className="panel overview-batches-panel"><div className="panel-head"><div><div className="panel-kicker">最近收件</div><h3>資料批次</h3></div><button className="text-button" onClick={() => onNavigate('資料收件')}>查看全部 →</button></div>{latestImports.length ? <div className="batch-list">{latestImports.map((item) => <div className="batch-row" key={item.id}><span className="batch-icon">↳</span><div><strong>{item.filename ?? item.id}</strong><small>{formatDate(item.created_at)}</small></div><ImportStatus status={item.status} /></div>)}</div> : <div className="empty overview-empty">目前還沒有收件資料。上傳一個 CSV 或 Excel 檔案開始。</div>}</article><article className="panel overview-policy-panel"><div className="panel-kicker">目前資料範圍</div><h3>研究結果管控</h3><div className="policy-list"><div><span>資料來源</span><strong>本機合成資料</strong></div><div><span>研究結果</span><strong>鎖定</strong></div><div><span>操作範圍</span><strong>目前專案</strong></div></div><button className="button-quiet" onClick={() => onNavigate('研究工作')}>查看研究結果 →</button></article></section>
  </div>
}

function DeadLetterWorkspace({ response, loading, canReconcile, onRefresh, onReconcile }: { response: DeadLetterResponse | null; loading: boolean; canReconcile: boolean; onRefresh: () => void; onReconcile: () => void }) {
  const items = response?.dead_letters ?? []
  const openCount = response?.counts.OPEN ?? 0
  return <div className="dead-letter-workspace" data-enter>
    <section className="dead-letter-hero"><div><div className="kicker">平台管理 · 失敗任務</div><h2>失敗任務</h2><p>背景工作異常時會在這裡列出。管理員可查看原因、重試次數與處理狀態。</p></div><div className="dead-letter-metric"><strong>{openCount}</strong><span>待處理任務</span><small>目前專案範圍</small></div></section>
    <section className="panel dead-letter-panel" aria-label="失敗背景工作"><div className="panel-head"><div><div className="panel-kicker">背景工作隔離區</div><h3>需要處理的任務</h3></div><div className="dead-letter-actions"><button className="button-outline" onClick={onRefresh} disabled={loading}>{loading ? '讀取中…' : '重新整理'}</button><button className="button-secondary dead-letter-reconcile" onClick={onReconcile} disabled={!canReconcile || loading}>{loading ? '處理中…' : '執行 reconciliation'}</button></div></div>{!canReconcile && <div className="permission-lock dead-letter-permission">只有系統管理員可以執行 reconciliation；其他角色可查看目前專案的失敗原因。</div>}{items.length ? <div className="dead-letter-list">{items.map((item) => <article className="dead-letter-row" key={item.id}><div className={`dead-letter-mark is-${item.status.toLowerCase()}`}>{item.status === 'OPEN' ? '!' : '✓'}</div><div className="dead-letter-copy"><div className="dead-letter-title"><strong>{item.job_id}</strong><span className={`state-chip state-${item.status.toLowerCase()}`}>{item.status}</span></div><div className="dead-letter-meta"><span>來源 {item.source}</span><span>嘗試 {item.attempts} 次</span><span>{formatDate(item.created_at)}</span></div><p>{item.reason}</p></div></article>)}</div> : <div className="dead-letter-empty"><span>✓</span><div><h3>目前沒有隔離任務</h3><p>背景工作若達到重試上限，會在這裡留下可追溯的處理紀錄。</p></div></div>}<div className="lock-note dead-letter-note">來源：{response?.scope ? `project ${response.scope}` : 'project-scoped API'} · reconciliation 只修復 durable 狀態，不產生研究結果 · release state: LOCKED。</div></section>
  </div>
}

function NotificationsWorkspace({ notifications, unreadCount, loading, onRefresh, onRead, onOpenResearch }: { notifications: NotificationItem[]; unreadCount: number; loading: boolean; onRefresh: () => void; onRead: (id: string) => void; onOpenResearch: () => void }) {
  return (
    <div className="notification-workspace" data-enter>
      <section className="notification-hero"><div><div className="kicker">P6 / DATABASE WORKFLOW NOTIFICATIONS</div><h2>工作通知</h2><p>查看目前 project scope 的背景工作狀態與研究草稿檢查提醒。</p></div><div className="notification-count"><strong>{unreadCount}</strong><span>未讀通知</span></div></section>
      <section className="panel notification-panel" aria-label="研究工作通知列表"><div className="panel-head"><div><div className="panel-kicker">NOTIFICATION CENTER</div><h3>進度與檢查事項</h3></div><button className="button-outline" onClick={onRefresh} disabled={loading}>{loading ? '讀取中…' : '重新整理'}</button></div>{notifications.length ? <div className="notification-list">{notifications.map((item) => { const draftReady = item.kind === 'JOB_DRAFT_READY'; const failed = item.kind === 'JOB_FAILED'; return <article className={`notification-row ${item.status === 'UNREAD' ? 'is-unread' : ''}`} key={item.id}><div className={`notification-mark ${draftReady ? 'is-ready' : failed ? 'is-failed' : ''}`} aria-hidden="true">{draftReady ? '✓' : failed ? '!' : '•'}</div><div className="notification-copy"><div className="notification-row-head"><strong>{item.title}</strong><span className={`state-chip state-${(item.payload_json.job_status ?? 'queued').toLowerCase()}`}>{item.payload_json.job_status ?? 'QUEUED'}</span></div><p>{item.message}</p><div className="notification-meta"><span>工作 {item.job_id}</span><span>{formatDate(item.created_at)}</span><span>{item.payload_json.release_state ?? 'LOCKED'}</span></div></div><div className="notification-actions">{draftReady && <button className="text-button" onClick={onOpenResearch}>查看研究工作 →</button>}{item.status === 'UNREAD' && <button className="button-quiet" onClick={() => onRead(item.id)}>標記已讀</button>}</div></article>})}</div> : <div className="notification-empty"><span>◎</span><div><h3>目前沒有通知</h3><p>新的研究工作狀態會在資料庫寫入後顯示。建立工作或等待背景程序完成後，請重新整理。</p></div></div>}<div className="lock-note notification-note">來源：{notifications.length ? 'database notification center' : 'project-scoped notification query'} · synthetic data only · release LOCKED</div></section>
    </div>
  )
}

function OperationsWorkspace({ operations, loading, onRefresh }: { operations: OperationsStatus | null; loading: boolean; onRefresh: () => void }) {
  const health = operations?.health
  const jobs = operations?.jobs.by_status ?? {}
  const outbox = operations?.outbox.by_status ?? {}
  const lease = operations?.scheduler.lease
  const state = (value: boolean | undefined) => value ? 'READY' : 'CHECK'

  return (
    <div className="operations-workspace" data-enter>
      <section className="operations-hero"><div><div className="kicker">P5 / LOCAL OPERATIONS ACCEPTANCE</div><h2>運維驗收狀態</h2><p>服務健康、背景工作、outbox、watchdog 與 release policy 均由 API 回傳，按目前 scope 顯示。</p></div><div className={`release-seal ${operations?.release.locked ? 'is-pending' : 'is-verified'}`}><span>RESEARCH RELEASE</span><strong>{operations?.release.locked ? 'LOCKED' : 'OPEN'}</strong><small>{operations?.release.origin ?? '等待 API'}</small></div></section>

      <section className="operations-grid" aria-label="本機運維狀態"><article className="panel operations-service-panel"><div className="panel-head"><div><div className="panel-kicker">SERVICE BASELINE</div><h3>服務基線</h3></div><button className="button-outline" onClick={onRefresh} disabled={loading}>{loading ? '讀取中…' : '重新整理'}</button></div><div className="operations-list"><div><span>DATABASE</span><strong>{health?.database_mode ?? '—'}</strong><em className="ops-state ready">{health ? 'READY' : 'WAITING'}</em></div><div><span>AUTH</span><strong>{health?.p4.auth_mode ?? '—'} · {health?.p4.secret_provider ?? '—'}</strong><em className={`ops-state ${health?.p4.oidc_configured ? 'ready' : 'check'}`}>{state(health?.p4.oidc_configured)}</em></div><div><span>RELEASE LOCK</span><strong>{operations?.release.metric ?? '—'}</strong><em className={`ops-state ${operations?.release.locked ? 'ready' : 'alert'}`}>{operations?.release.locked ? 'LOCKED' : 'CHECK'}</em></div><div><span>DEAD-LETTER</span><strong>{operations?.dead_letters?.by_status.OPEN ?? 0} open</strong><em className={`ops-state ${(operations?.dead_letters?.by_status.OPEN ?? 0) === 0 ? 'ready' : 'alert'}`}>{(operations?.dead_letters?.by_status.OPEN ?? 0) === 0 ? 'CLEAR' : 'CHECK'}</em></div></div></article><article className="panel operations-worker-panel"><div className="panel-kicker">WORKER / OUTBOX</div><h3>背景工作狀態</h3><div className="ops-metric-row"><div><span>QUEUED</span><strong>{jobs.QUEUED ?? 0}</strong></div><div><span>RUNNING</span><strong>{jobs.RUNNING ?? 0}</strong></div><div><span>STALE</span><strong className={(operations?.jobs.stale_running ?? 0) > 0 ? 'text-alert' : ''}>{operations?.jobs.stale_running ?? 0}</strong></div><div><span>PENDING OUTBOX</span><strong>{operations?.outbox.pending ?? 0}</strong></div></div><div className="ops-detail"><span>Celery {health?.worker.celery_connected ? 'connected' : 'not connected'} · broker {health?.worker.broker_configured ? 'configured' : 'not configured'}</span><span>DISPATCHED {outbox.DISPATCHED ?? 0} · FAILED_STALE {outbox.FAILED_STALE ?? 0}</span></div></article></section>

      <section className="operations-grid"><article className="panel operations-scheduler-panel"><div className="panel-kicker">SCHEDULER / WATCHDOG</div><h3>租約與 heartbeat</h3>{lease ? <div className="lease-detail"><div><span>HOLDER</span><strong>{lease.holder_id}</strong></div><div><span>LEASE UNTIL</span><strong>{formatDate(lease.lease_until)}</strong></div><div><span>HEARTBEAT</span><strong>{formatDate(lease.heartbeat_at)}</strong></div></div> : <div className="empty">尚未取得 scheduler lease · watchdog timeout {operations?.scheduler.watchdog_timeout_seconds ?? '—'} 秒。</div>}<div className="lock-note">API · `/api/v1/operations/status` · scope {operations?.scope ?? '—'}</div></article><article className="panel operations-release-panel"><div className="panel-kicker">RELEASE POLICY</div><h3>科研放行條件</h3><div className="release-checks"><div><span>origin</span><strong>{operations?.release.origin ?? '—'}</strong></div><div><span>scientific release</span><strong>{String(operations?.release.scientific_release ?? '—')}</strong></div><div><span>prediction release</span><strong>{String(operations?.release.prediction_release ?? '—')}</strong></div></div><div className="lock-note">release state: LOCKED</div></article></section>
    </div>
  )
}

function AuditWorkspace({ response, integrity, loading, onRefresh }: { response: AuditResponse | null; integrity: AuditIntegrity | null; loading: boolean; onRefresh: () => void }) {
  const events = response?.events ?? []
  return <div className="audit-workspace" data-enter>
    <section className="audit-hero"><div><div className="kicker">P16 / APPEND-ONLY GOVERNANCE TRACE</div><h2>稽核歷程</h2><p>只呈現目前 project scope 的關鍵操作紀錄；事件與操作同一交易寫入，保留 actor、資源、理由與事件雜湊。</p></div><div className="audit-hero-meta"><strong>{events.length}</strong><span>recent events</span><small>{response?.scope ?? '等待 API'}</small></div></section>
    <section className="panel audit-panel" aria-label="project 稽核事件"><div className="panel-head"><div><div className="panel-kicker">AUDIT EVENTS / READ ONLY</div><h3>操作紀錄</h3></div><div className="audit-head-actions"><span className={`audit-integrity ${integrity?.status === 'PASS' ? 'is-pass' : 'is-blocked'}`}>{integrity ? `完整性 ${integrity.status}` : '完整性檢查中'}</span><button className="button-outline" onClick={onRefresh} disabled={loading}>{loading ? '讀取中…' : '重新整理'}</button></div></div>{events.length ? <div className="audit-list">{events.map((event) => <article className="audit-row" key={event.id}><div className="audit-mark">↳</div><div className="audit-copy"><div className="audit-top"><strong>{event.action}</strong><span>{event.resource_type} · {event.resource_id}</span></div><div className="audit-meta"><span>{event.actor_role} · {event.actor_id}</span><span>{formatDate(event.created_at)}</span><code>{event.event_hash.slice(0, 16)}…</code></div>{event.reason && <p>{event.reason}</p>}</div></article>)}</div> : <div className="audit-empty"><span>◎</span><div><h3>目前沒有稽核事件</h3><p>完成收件、凍結、研究工作或審查等操作後，這裡會顯示 append-only 事件。</p></div></div>}<div className="lock-note audit-note">來源：{response?.source ?? 'project-scoped audit query'} · {integrity ? `已檢查 ${integrity.checked_events} 筆事件` : '尚未完成完整性檢查'} · 不含 raw payload、token 或 secret · research release LOCKED</div></section>
  </div>
}

function ImportStatus({ status }: { status: string }) {
  return <span className={`pill ${status.toLowerCase()}`}>{status}</span>
}

function IntakeWorkspace({ dashboard, canImport, userRole, file, onFileChange, preflight, busy, onPreflight, onSubmit, onIoT, onSelectImport, selectedImport }: { dashboard: Dashboard | null; canImport: boolean; userRole: string; file: File | null; onFileChange: (file: File | null) => void; preflight: ImportResponse | null; busy: boolean; onPreflight: () => void; onSubmit: () => void; onIoT: () => void; onSelectImport: (id: string) => void; selectedImport: ImportDetail | null }) {
  const imports = dashboard?.imports ?? []
  return <div className="intake-workspace" data-enter>
    <section className="intake-hero"><div><div className="kicker">P1 / DATA INTAKE</div><h2>資料收件</h2><p>CSV／XLSX 與 IoT 事件共用同一份標準化資料契約。每批資料都保留原始來源、雜湊、project scope 與 QC 狀態。</p></div><div className="intake-hero-metric"><strong>{dashboard?.counts.observations_total ?? '—'}</strong><span>目前 observations</span><small>{dashboard?.counts.observations_qc_pass ?? 0} 筆 QC PASS</small></div></section>
    <section className="intake-work-grid"><article className="panel intake-panel"><div className="panel-kicker">MANUAL FILE</div><h3>人工檔案收件</h3><p className="muted">先做 preflight，再由使用者確認預覽後寫入 normalized observations。</p>{!canImport && <div className="permission-lock">角色 {userRole} 僅可查看資料。</div>}<div className={`intake-block ${canImport ? '' : 'is-locked'}`}><label htmlFor="intake-file">CSV / XLSX</label><input id="intake-file" type="file" accept=".csv,.xlsx" disabled={!canImport} onChange={(event) => onFileChange(event.target.files?.[0] ?? null)} /><button className="button-secondary" disabled={!canImport || !file || busy} onClick={onPreflight}>{busy ? '處理中…' : '執行 Preflight'}</button>{preflight && <div className="preflight"><span className="check">✓</span><div><strong>{preflight.import.id}</strong><small>{preflight.preflight?.status ?? preflight.import.status} · SHA-256 {preflight.source_provenance.sha256.slice(0, 12)}…</small></div><button disabled={!canImport || busy} onClick={onSubmit}>確認提交</button></div>}</div></article><article className="panel intake-panel"><div className="panel-kicker">IOT EVENT</div><h3>虛構設備回傳</h3><p className="muted">設備事件由 API 驗證並持久化，包含 token、device scope 與 sequence。</p><div className="iot-contract"><div><span>DEVICE</span><strong>SYN-DEVICE-001</strong></div><div><span>MEASUREMENTS</span><strong>salinity · do</strong></div><div><span>FIRMWARE</span><strong>SYNTHETIC_ONLY</strong></div></div><button className="button-outline" disabled={!canImport || busy} onClick={onIoT}>送出 IoT 事件</button><div className="lock-note">事件狀態：已持久化 · 研究結果鎖定。</div></article></section>
    <section className="panel intake-batches-panel" aria-label="資料收件批次"><div className="panel-head"><div><div className="panel-kicker">PROJECT-SCOPED INTAKE</div><h3>收件批次</h3></div><span className="source-badge">{imports.length} visible</span></div>{imports.length ? <div className="batch-table">{imports.map((item) => <button className="batch-table-row" key={item.id} onClick={() => onSelectImport(item.id)}><span><strong>{item.filename ?? item.id}</strong><small>{item.id} · {formatDate(item.created_at)}</small></span><ImportStatus status={item.status} /></button>)}</div> : <div className="empty">目前 project 尚無收件批次。</div>}</section>
    {selectedImport && <section className="panel provenance-panel" aria-label="原始來源追溯"><div className="panel-head"><div><div className="panel-kicker">SOURCE PROVENANCE</div><h3>{selectedImport.artifact.filename}</h3></div><ImportStatus status={selectedImport.import.status} /></div><div className="provenance-grid"><div><span>SHA-256</span><strong>{selectedImport.source_provenance.sha256}</strong></div><div><span>SOURCE ID</span><strong>{selectedImport.source_provenance.source_id}</strong></div><div><span>RECEIVED BY</span><strong>{selectedImport.source_provenance.received_by}</strong></div><div><span>MAPPING</span><strong>{selectedImport.source_provenance.mapping_version}</strong></div></div><div className="lock-note">原始檔案：唯讀保留 · 收件與 QC 狀態由 API 管理。</div></section>}
  </div>
}

function QCReviewPanel({ canQC, userRole, loading, onReview }: { canQC: boolean; userRole: string; loading: boolean; onReview: (decision: 'PASS' | 'REJECT', reason: string) => Promise<void> }) {
  const [reason, setReason] = useState('本批次已完成合成資料欄位、範圍與來源追溯檢查。')
  const [submitting, setSubmitting] = useState(false)
  const submit = async (decision: 'PASS' | 'REJECT') => {
    if (reason.trim().length < 10) return
    setSubmitting(true)
    try { await onReview(decision, reason.trim()) } finally { setSubmitting(false) }
  }
  return <div className="qc-review-actions"><div><div className="panel-kicker">QC REVIEW / ONE-TIME DECISION</div><h4>人工 QC 決策</h4></div><label htmlFor="qc-review-reason">決策理由</label><textarea id="qc-review-reason" value={reason} onChange={(event) => setReason(event.target.value)} minLength={10} maxLength={2000} rows={3} disabled={!canQC || loading || submitting} />{!canQC && <div className="permission-lock">角色 {userRole} 可查看批次。</div>}<div className="review-buttons"><button className="button-primary" disabled={!canQC || loading || submitting || reason.trim().length < 10} onClick={() => void submit('PASS')}>確認 QC PASS</button><button className="button-outline" disabled={!canQC || loading || submitting || reason.trim().length < 10} onClick={() => void submit('REJECT')}>標記 QC REJECT</button></div><div className="lock-note">決策會寫入批次歷程與稽核事件。</div></div>
}

function QualityAnalyticsPanel({ summary, onDownload }: { summary: QualitySummary | null; onDownload: () => Promise<void> }) {
  return <section className="panel quality-analytics-panel" aria-label="觀測品質分析"><div className="panel-head"><div><div className="panel-kicker">P26 / OBSERVATION QUALITY ANALYTICS</div><h3>觀測品質分析</h3></div><div className="quality-analytics-actions"><span className="source-badge">{summary?.observations_total ?? 0} observations</span><button className="button-quiet" onClick={() => void onDownload()}>下載 QC PASS CSV</button></div></div>{summary ? <><div className="quality-analytics-metrics"><div><span>PASS</span><strong>{summary.qc_status_counts.PASS ?? 0}</strong></div><div><span>REVIEW</span><strong>{summary.qc_status_counts.REVIEW ?? 0}</strong></div><div><span>REJECT</span><strong>{summary.qc_status_counts.REJECT ?? 0}</strong></div><div><span>MISSING VALUE</span><strong>{summary.missing_values}</strong></div></div><div className="quality-analytics-chart">{summary.figure ? <Plot data={summary.figure.data} layout={{ ...summary.figure.layout, autosize: true, height: 300, paper_bgcolor: 'transparent', plot_bgcolor: 'transparent', font: { color: '#54756d', size: 10 } }} config={{ responsive: true, displaylogo: false }} useResizeHandler style={{ width: '100%', height: '100%' }} /> : <div className="empty">目前沒有 observation 品質資料。</div>}</div><div className="quality-variable-list">{summary.variables.map((variable) => <div key={variable.variable_code}><strong>{variable.variable_code}</strong><span>{variable.observations} rows · PASS {variable.qc.PASS ?? 0} · REVIEW {variable.qc.REVIEW ?? 0} · missing {variable.missing_values}</span></div>)}</div></> : <div className="empty">等待 API 品質摘要。</div>}<div className="lock-note">來源：{summary?.source ?? 'PostgreSQL observation query'} · release state: LOCKED。</div></section>
}

function QualityWorkspace({ dashboard, selectedImport, qcHistory, qualitySummary, onSelectImport, canQC, userRole, loading, onQcReview, onDownload }: { dashboard: Dashboard | null; selectedImport: ImportDetail | null; qcHistory: QCHistoryResponse | null; qualitySummary: QualitySummary | null; onSelectImport: (id: string) => void; canQC: boolean; userRole: string; loading: boolean; onQcReview: (decision: 'PASS' | 'REJECT', reason: string) => Promise<void>; onDownload: () => Promise<void> }) {
  const imports = dashboard?.imports ?? []
  const counts = imports.reduce<Record<string, number>>((result, item) => { result[item.status] = (result[item.status] ?? 0) + 1; return result }, {})
  return <div className="quality-workspace" data-enter>
    <section className="quality-hero"><div><div className="kicker">P1 / QUALITY CONTROL</div><h2>品質管理</h2><p>只呈現 API 與資料庫回傳的批次狀態、QC 計數與原始來源，不將缺少資料誤判成零。</p></div><div className="quality-summary"><strong>{dashboard?.counts.observations_qc_pass ?? 0}</strong><span>QC PASS observations</span></div></section>
    <section className="quality-kpi-grid"><article className="panel"><span>QC_PASS</span><strong>{counts.QC_PASS ?? 0}</strong><small>可供時間序列與快照審查</small></article><article className="panel"><span>QC_REVIEW</span><strong>{counts.QC_REVIEW ?? 0}</strong><small>需要人工檢查</small></article><article className="panel"><span>QC_REJECT</span><strong>{counts.QC_REJECT ?? 0}</strong><small>不進入合格序列</small></article><article className="panel"><span>PREFLIGHTED</span><strong>{counts.PREFLIGHTED ?? 0}</strong><small>尚待使用者確認提交</small></article></section>
    <QualityAnalyticsPanel summary={qualitySummary} onDownload={onDownload} />
    <section className="panel quality-table-panel" aria-label="批次品質狀態"><div className="panel-head"><div><div className="panel-kicker">QC STATUS FROM API</div><h3>批次品質狀態</h3></div><span className="source-badge">project scoped</span></div>{imports.length ? <div className="batch-table">{imports.map((item) => <button className="batch-table-row" key={item.id} onClick={() => onSelectImport(item.id)}><span><strong>{item.filename ?? item.id}</strong><small>{item.qc_summary_json ? Object.entries(item.qc_summary_json).map(([key, value]) => `${key} ${typeof value === 'object' ? JSON.stringify(value) : value}`).join(' · ') : '尚未提交 QC 計數'}</small></span><ImportStatus status={item.status} /></button>)}</div> : <div className="empty">目前沒有可檢查的批次。</div>}</section>
    {selectedImport && <section className="panel quality-detail-panel" aria-label="批次品質詳細資料"><div className="panel-head"><div><div className="panel-kicker">BATCH DETAIL</div><h3>{selectedImport.import.id}</h3></div><ImportStatus status={selectedImport.import.status} /></div><div className="quality-detail-grid">{Object.entries(selectedImport.import.qc_summary_json ?? {}).filter(([key]) => key !== 'review').map(([key, value]) => <div key={key}><span>{key}</span><strong>{String(value)}</strong></div>)}{selectedImport.import.qc_summary_json?.review && <div><span>QC REVIEW</span><strong>{selectedImport.import.qc_summary_json.review.decision} · {selectedImport.import.qc_summary_json.review.reviewer_role}</strong></div>}<div><span>ORIGINAL RETAINED</span><strong>{selectedImport.source_provenance.original_retained_read_only ? 'YES' : 'CHECK'}</strong></div></div>{selectedImport.import.status === 'QC_REVIEW' && <QCReviewPanel canQC={canQC} userRole={userRole} loading={loading} onReview={onQcReview} />}{qcHistory && <div className="qc-history"><div className="panel-kicker">QC HISTORY / API TRACE</div><h4>收件與品質變更歷程</h4>{qcHistory.events.length ? <div className="qc-history-list">{qcHistory.events.map((event) => <article className="qc-history-row" key={event.id}><span className="qc-history-mark">↳</span><div><strong>{event.action}</strong><small>{event.actor_role} · {event.actor_id} · {formatDate(event.created_at)}</small>{event.reason && <p>{event.reason}</p>}</div></article>)}</div> : <div className="empty">目前尚無可顯示的 QC 事件。</div>}</div>}<div className="lock-note">QC 結果與來源追溯由 API 回傳；時間序列只顯示 QC PASS。</div></section>}
  </div>
}

function TimeSeriesWorkspace({ figure, variable, onVariableChange, loading }: { figure: FigurePayload | null; variable: string; onVariableChange: (value: string) => void; loading: boolean }) {
  return <div className="series-workspace" data-enter><section className="series-hero"><div><div className="kicker">P1 / QUALIFIED OBSERVATIONS</div><h2>時間序列</h2><p>圖表讀取目前 project／farm scope 內的 QC PASS observations；資料缺口會保留原狀。</p></div><div className="series-hero-metric"><strong>{figure?.points ?? 0}</strong><span>qualified points</span></div></section><section className="panel series-chart-panel" aria-label="合格觀測時間序列"><div className="panel-head"><div><div className="panel-kicker">PLOTLY / POSTGRESQL QUERY</div><h3>{figure?.variable_code ?? variable} 合格觀測</h3></div><select value={variable} onChange={(event) => onVariableChange(event.target.value)} aria-label="選擇變項"><option value="salinity">鹽度 · g/kg</option><option value="do">溶氧 · mg/L</option><option value="temperature">水溫 · degC</option></select></div><div className="series-chart-wrap">{figure ? <Plot data={figure.figure.data} layout={{ ...figure.figure.layout, autosize: true }} config={{ responsive: true, displaylogo: false }} useResizeHandler style={{ width: '100%', height: '100%' }} /> : <div className="empty">{loading ? '讀取合格序列…' : '目前 scope 沒有合格觀測。'}</div>}</div><div className="chart-foot"><span><i className="legend-line" /> source: PostgreSQL observation query</span><span>{figure?.points ?? 0} points · no gap smoothing</span></div></section><div className="lock-note">資料來源與 QC 狀態由 API 回傳 · release state: LOCKED。</div></div>
}

function AuthenticatedWorkspace({ user, logout }: { user: AuthUser; logout: () => Promise<void> }) {
  const roleCapabilities = capabilitiesForRole(user.role)
  const can = (capability: Capability) => hasCapability(user.role, capability)
  const [active, setActive] = useState('總覽')
  const [dashboard, setDashboard] = useState<Dashboard | null>(null)
  const [snapshots, setSnapshots] = useState<SnapshotItem[]>([])
  const [readiness, setReadiness] = useState<ResearchReadiness | null>(null)
  const [selectionPreview, setSelectionPreview] = useState<SnapshotSelectionPreview | null>(null)
  const [snapshotVerification, setSnapshotVerification] = useState<SnapshotManifestVerification | null>(null)
  const [qualitySummary, setQualitySummary] = useState<QualitySummary | null>(null)
  const [figure, setFigure] = useState<FigurePayload | null>(null)
  const [variable, setVariable] = useState('salinity')
  const [file, setFile] = useState<File | null>(null)
  const [preflight, setPreflight] = useState<ImportResponse | null>(null)
  const [selectedImport, setSelectedImport] = useState<ImportDetail | null>(null)
  const [qcHistory, setQcHistory] = useState<QCHistoryResponse | null>(null)
  const [jobs, setJobs] = useState<ResearchJob[]>([])
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null)
  const [jobDetail, setJobDetail] = useState<ResearchJobDetail | null>(null)
  const [research, setResearch] = useState<ResearchResult | null>(null)
  const [lifecycle, setLifecycle] = useState<JobLifecycleResponse | null>(null)
  const [comparison, setComparison] = useState<ResearchComparison | null>(null)
  const [comparisonLoading, setComparisonLoading] = useState(false)
  const [provenance, setProvenance] = useState<ResearchProvenance | null>(null)
  const [downloadAudit, setDownloadAudit] = useState<DownloadAuditResponse | null>(null)
  const [demoCatalog, setDemoCatalog] = useState<DemoCatalog | null>(null)
  const [selectedDemoId, setSelectedDemoId] = useState('white-shrimp')
  const [demoFlow, setDemoFlow] = useState<DemoFlow | null>(null)
  const [releaseGate, setReleaseGate] = useState<ReleaseGate | null>(null)
  const [notifications, setNotifications] = useState<NotificationResponse>({ notifications: [], unread_count: 0, scope: '', source: '' })
  const [operations, setOperations] = useState<OperationsStatus | null>(null)
  const [deadLetters, setDeadLetters] = useState<DeadLetterResponse | null>(null)
  const [audit, setAudit] = useState<AuditResponse | null>(null)
  const [auditIntegrity, setAuditIntegrity] = useState<AuditIntegrity | null>(null)
  const [auditLoading, setAuditLoading] = useState(false)
  const [researchLoading, setResearchLoading] = useState(false)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  const compareResearchRuns = async (jobIds: string[]) => {
    if (!jobIds.length) { setComparison(null); return }
    setComparisonLoading(true)
    try {
      setComparison(await api<ResearchComparison>(`/api/v1/research-runs/compare?job_ids=${encodeURIComponent(jobIds.join(','))}`))
    } catch (error) {
      setComparison(null)
      setMessage(`研究工作比較讀取失敗：${(error as Error).message}`)
    } finally { setComparisonLoading(false) }
  }

  const loadJobContext = async (job: ResearchJob) => {
    setSelectedJobId(job.id)
    try {
      setJobDetail(await api<ResearchJobDetail>(`/api/v1/analysis-jobs/${job.id}`))
    } catch {
      setJobDetail(null)
    }
    if (job.status === 'SUCCEEDED') {
      try {
        const [nextResearch, history] = await Promise.all([
          api<ResearchResult>(`/api/v1/analysis-jobs/${job.id}/research`),
          api<RevisionHistory>(`/api/v1/analysis-jobs/${job.id}/history`),
        ])
        setResearch({ ...nextResearch, history })
        try { setComparison(await api<ResearchComparison>(`/api/v1/research-runs/compare?job_ids=${encodeURIComponent(job.id)}`)) } catch { setComparison(null) }
        try { setProvenance(await api<ResearchProvenance>(`/api/v1/analysis-jobs/${job.id}/provenance`)) } catch { setProvenance(null) }
      } catch (error) {
        setResearch(null)
        setComparison(null)
        setProvenance(null)
        setMessage(`研究工作結果讀取失敗：${(error as Error).message}`)
      }
    } else {
      setResearch(null)
      setComparison(null)
      setProvenance(null)
    }
    try {
      setReleaseGate(await api<ReleaseGate>(`/api/v1/analysis-jobs/${job.id}/release-gate`))
    } catch {
      setReleaseGate(null)
    }
    try {
      setLifecycle(await api<JobLifecycleResponse>(`/api/v1/analysis-jobs/${job.id}/lifecycle`))
    } catch {
      setLifecycle(null)
    }
    try {
      setDownloadAudit(await api<DownloadAuditResponse>(`/api/v1/analysis-jobs/${job.id}/download-history`))
    } catch {
      setDownloadAudit(null)
    }
  }

  const selectResearchJob = async (job: ResearchJob) => {
    setResearchLoading(true)
    try {
      await loadJobContext(job)
    } finally {
      setResearchLoading(false)
    }
  }

  const refresh = async (preferredJobId?: string) => {
    setResearchLoading(true)
    try {
      const [nextDashboard, nextSnapshots, nextReadiness, nextQualitySummary, nextJobs, nextOperations, nextNotifications, nextDeadLetters, nextDemoCatalog] = await Promise.all([api<Dashboard>('/api/v1/dashboard'), api<SnapshotItem[]>('/api/v1/snapshots'), api<ResearchReadiness>('/api/v1/research-readiness'), api<QualitySummary>(`/api/v1/observations/quality-summary?farm_id=${encodeURIComponent(user.farmId ?? 'SYN-FARM-01')}`), api<ResearchJob[]>('/api/v1/analysis-jobs'), api<OperationsStatus>('/api/v1/operations/status'), api<NotificationResponse>('/api/v1/notifications'), api<DeadLetterResponse>('/api/v1/operations/dead-letters'), api<DemoCatalog>('/api/v1/demo/species')])
      setDashboard(nextDashboard)
      setSnapshots(nextSnapshots)
      setReadiness(nextReadiness)
      setQualitySummary(nextQualitySummary)
      setJobs(nextJobs)
      setOperations(nextOperations)
      setNotifications(nextNotifications)
      setDeadLetters(nextDeadLetters)
      setDemoCatalog(nextDemoCatalog)
      if (!nextDemoCatalog.species.some((item) => item.id === selectedDemoId)) setSelectedDemoId(nextDemoCatalog.species[0]?.id ?? 'white-shrimp')
      try {
        const nextFigure = await api<FigurePayload>(`/api/v1/observations/series?variable_code=${encodeURIComponent(variable)}&farm_id=${encodeURIComponent(user.farmId ?? 'SYN-FARM-01')}`)
        setFigure(nextFigure)
      } catch (error) {
        setFigure(null)
        setMessage((error as Error).message)
      }
      const selectedJob = nextJobs.find((job) => job.id === preferredJobId) ?? nextJobs.find((job) => job.id === selectedJobId) ?? nextJobs.find((job) => job.status === 'SUCCEEDED') ?? nextJobs[0]
      if (selectedJob) {
        await loadJobContext(selectedJob)
      } else {
        setSelectedJobId(null)
        setJobDetail(null)
        setResearch(null)
        setComparison(null)
        setProvenance(null)
        setDownloadAudit(null)
        setReleaseGate(null)
        setLifecycle(null)
      }
    } finally {
      setResearchLoading(false)
    }
  }

  const selectImport = async (importId: string) => {
    try {
      const [detail, history] = await Promise.all([
        api<ImportDetail>(`/api/v1/imports/${importId}`),
        api<QCHistoryResponse>(`/api/v1/imports/${importId}/qc-history`),
      ])
      setSelectedImport(detail)
      setQcHistory(history)
    } catch (error) {
      setQcHistory(null)
      setMessage(`批次詳細資料讀取失敗：${(error as Error).message}`)
    }
  }

  const loadAudit = async () => {
    if (!can('admin')) return
    setAuditLoading(true)
    try {
      const [events, integrity] = await Promise.all([
        api<AuditResponse>('/api/v1/audit-events?limit=100'),
        api<AuditIntegrity>('/api/v1/audit-events/integrity'),
      ])
      setAudit(events)
      setAuditIntegrity(integrity)
    }
    catch (error) { setMessage(`稽核歷程讀取失敗：${(error as Error).message}`) }
    finally { setAuditLoading(false) }
  }

  const reconcileOperations = async () => {
    if (!can('admin')) { setMessage('只有系統管理員可以執行 reconciliation。'); return }
    setBusy(true)
    try {
      const result = await api<ReconciliationResponse>('/api/v1/operations/reconcile', { method: 'POST' })
      setMessage(`失敗任務整理完成：掃描 ${result.scanned} 筆。`)
      await refresh()
    } catch (error) { setMessage(`失敗任務整理失敗：${(error as Error).message}`) } finally { setBusy(false) }
  }

  useEffect(() => { refresh().catch((error: Error) => setMessage(error.message)) }, [variable])
  useEffect(() => { if (active === '稽核歷程') void loadAudit() }, [active])

  const submitImport = async () => {
    if (!can('import')) { setMessage(`角色 ${user.role} 沒有資料收件權限。`); return }
    if (!file) return
    setBusy(true); setMessage('')
    try {
      const form = new FormData()
      form.append('file', file); form.append('purpose', 'monitoring'); form.append('project_id', 'SYNTHETIC-PROJECT'); form.append('farm_id', 'SYN-FARM-01'); form.append('pond_id', 'SYN-POND-01'); form.append('cycle_id', 'SYN-CYCLE-01')
      const checked = await api<ImportResponse>('/api/v1/imports/preflight', { method: 'POST', body: form })
      setPreflight(checked); setSelectedImport(checked); setMessage(`Preflight 完成：${checked.import.id}`)
    } catch (error) { setMessage((error as Error).message) } finally { setBusy(false) }
  }

  const confirmImport = async () => {
    if (!can('import')) { setMessage(`角色 ${user.role} 沒有資料提交權限。`); return }
    if (!preflight) return
    setBusy(true)
    try {
      const result = await api<ImportResponse>(`/api/v1/imports/${preflight.import.id}/submit`, { method: 'POST', body: JSON.stringify({ acknowledge_preview: true }), headers: { 'Content-Type': 'application/json' } })
      setMessage(`已提交收件：${result.import.status}；原始檔案仍以 SHA-256 追溯。`); setPreflight(result); await refresh(); await selectImport(result.import.id)
    } catch (error) { setMessage((error as Error).message) } finally { setBusy(false) }
  }

  const reviewImport = async (decision: 'PASS' | 'REJECT', reason: string) => {
    if (!can('qc')) { setMessage(`角色 ${user.role} 沒有 QC review 權限。`); return }
    if (!selectedImport) return
    setBusy(true)
    try {
      const result = await api<{ import: ImportBatch }>(`/api/v1/imports/${selectedImport.import.id}/qc-review`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ decision, reason }) })
      setMessage(`QC 決策已記錄：${result.import.status}；release state 仍為 LOCKED。`)
      await refresh()
      await selectImport(result.import.id)
    } catch (error) { setMessage((error as Error).message) } finally { setBusy(false) }
  }

  const sendSyntheticIoT = async () => {
    if (!can('import')) { setMessage(`角色 ${user.role} 沒有 IoT 收件權限。`); return }
    setBusy(true)
    try {
      const sequenceNo = Math.floor(Date.now() / 1000)
      const result = await api<{ status: string; counts: Record<string, number> }>('/api/v1/iot/events', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Device-Token': 'synthetic-token' }, body: JSON.stringify({ schema_version: '0.1-proposed', device_id: 'SYN-DEVICE-001', event_id: `UI-${sequenceNo}`, sequence_no: sequenceNo, observed_at: new Date().toISOString(), measurements: [{ channel_id: 'SYN-SAL', variable_code: 'salinity', value: 20, unit: 'g/kg' }, { channel_id: 'SYN-DO', variable_code: 'do', value: 5.3, unit: 'mg/L' }], firmware_version: 'SYNTHETIC_ONLY' }) })
      setMessage(`IoT 已持久化後回應：${result.status}`); await refresh()
    } catch (error) { setMessage((error as Error).message) } finally { setBusy(false) }
  }

  const freezeSnapshot = async (payload: FreezePayload): Promise<SnapshotItem | null> => {
    if (!can('freeze')) { setMessage(`角色 ${user.role} 沒有 freeze 權限。`); return null }
    setBusy(true)
    try {
      const result = await api<{ snapshot: SnapshotItem }>('/api/v1/snapshots/freeze', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      setMessage(`研究 snapshot 已凍結：${result.snapshot.id}；release state 仍為 LOCKED。`)
      await refresh()
      return result.snapshot
    } catch (error) { setMessage((error as Error).message); return null } finally { setBusy(false) }
  }

  const validateSelection = async (importIds: string[]): Promise<SnapshotSelectionPreview | null> => {
    setBusy(true)
    try {
      const result = await api<SnapshotSelectionPreview>('/api/v1/snapshots/selection-preview', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ import_ids: importIds }) })
      setSelectionPreview(result)
      setMessage(result.ready_for_freeze ? `資料集驗證通過：${result.manifest_sha256.slice(0, 16)}…；可建立 snapshot。` : `資料集驗證被阻擋：${result.checks.filter((check) => check.status !== 'PASS').map((check) => check.code).join(', ')}`)
      return result
    } catch (error) {
      setSelectionPreview(null)
      setMessage(`資料集驗證失敗：${(error as Error).message}`)
      return null
    } finally { setBusy(false) }
  }

  const verifySnapshot = async (snapshotId: string) => {
    setBusy(true)
    try {
      const result = await api<SnapshotManifestVerification>(`/api/v1/snapshots/${encodeURIComponent(snapshotId)}/manifest-verification`)
      setSnapshotVerification(result)
      setMessage(result.verification_status === 'PASS' ? `snapshot 完整性驗證通過：${result.manifest_sha256.slice(0, 16)}…` : 'snapshot 完整性驗證被阻擋，請查看各項 check。')
    } catch (error) {
      setSnapshotVerification(null)
      setMessage(`snapshot 完整性驗證失敗：${(error as Error).message}`)
    } finally { setBusy(false) }
  }

  const createAnalysisJob = async (payload: AnalysisJobPayload): Promise<ResearchJob | null> => {
    if (!can('jobs')) { setMessage(`角色 ${user.role} 沒有 jobs 權限。`); return null }
    setBusy(true)
    try {
      const result = await api<{ job: ResearchJob; worker: string }>('/api/v1/analysis-jobs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      setSelectedJobId(result.job.id)
      setMessage(`研究工作已入列：${result.job.status} · ${result.worker}；release state 仍為 LOCKED。`)
      await refresh(result.job.id)
      return result.job
    } catch (error) { setMessage((error as Error).message); return null } finally { setBusy(false) }
  }

  const submitReview = async (decision: 'APPROVE' | 'RETURN', reason: string) => {
    if (user.role !== 'pi') { setMessage('只有 PI 可以提交研究審查決策。'); return }
    if (!research) return
    setBusy(true)
    try {
      await api(`/api/v1/analysis-jobs/${research.job_id}/review`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ decision, reason }) })
      setMessage(decision === 'APPROVE' ? 'PI 審查已記錄。' : '研究草稿已退回。')
      await refresh()
    } catch (error) { setMessage((error as Error).message) } finally { setBusy(false) }
  }

  const downloadResearch = async (format: 'csv' | 'pdf' | 'json') => {
    if (!research) return
    setBusy(true)
    try {
      const token = await getAccessToken()
      const response = await fetch(`/api/v1/analysis-jobs/${research.job_id}/exports.${format}`, { headers: token ? { Authorization: `Bearer ${token}` } : undefined })
      if (!response.ok) throw new Error(`匯出失敗（HTTP ${response.status}）`)
      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `research-draft-${research.job_id}.${format}`
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(url)
      try { setDownloadAudit(await api<DownloadAuditResponse>(`/api/v1/analysis-jobs/${research.job_id}/download-history`)) } catch { /* export already completed; audit can refresh with the next job read */ }
      setMessage(`${format.toUpperCase()} 研究草稿已產生。`)
    } catch (error) { setMessage((error as Error).message) } finally { setBusy(false) }
  }

  const updateDemoFlow = (update: Partial<DemoFlow>) => {
    setDemoFlow((current) => ({ speciesId: update.speciesId ?? current?.speciesId ?? selectedDemoId, ...current, ...update }))
  }

  const startDemoIntake = async (speciesId: string) => {
    if (!can('import')) { setMessage(`角色 ${user.role} 沒有資料收件權限。`); return }
    setBusy(true); setSelectedDemoId(speciesId); setMessage('')
    try {
      const token = await getAccessToken()
      const response = await fetch(`/api/v1/demo/species/${encodeURIComponent(speciesId)}/csv`, { headers: token ? { Authorization: `Bearer ${token}` } : undefined })
      if (!response.ok) throw new Error(`合成資料集讀取失敗（HTTP ${response.status}）`)
      const blob = await response.blob()
      const file = new File([blob], `${speciesId}-synthetic-demo.csv`, { type: 'text/csv' })
      const form = new FormData()
      form.append('file', file)
      form.append('purpose', 'monitoring')
      form.append('project_id', user.projectId)
      form.append('farm_id', user.farmId ?? 'SYN-FARM-01')
      form.append('pond_id', 'SYN-POND-01')
      form.append('cycle_id', 'SYN-CYCLE-01')
      const checked = await api<ImportResponse>('/api/v1/imports/preflight', { method: 'POST', body: form })
      if (checked.preflight?.duplicate_of) {
        const existing = await api<ImportDetail>(`/api/v1/imports/${encodeURIComponent(checked.preflight.duplicate_of)}`)
        setPreflight(existing)
        setSelectedImport(existing)
        setDemoFlow({ speciesId, importId: existing.import.id, importStatus: existing.import.status, sourceSha256: existing.source_provenance.sha256 })
        setMessage(`${speciesId} CSV 已有可追溯收件批次 ${existing.import.id}：沿用原始 observation，不重複寫入。`)
        await refresh()
        await selectImport(existing.import.id)
        return
      }
      setPreflight(checked)
      setSelectedImport(checked)
      setDemoFlow({ speciesId, importId: checked.import.id, importStatus: checked.import.status, sourceSha256: checked.source_provenance.sha256 })
      setMessage(`${speciesId} CSV 已送入資料收件：Preflight READY；請確認提交。`)
    } catch (error) { setMessage((error as Error).message) } finally { setBusy(false) }
  }

  const submitDemoIntake = async () => {
    if (!can('import')) { setMessage(`角色 ${user.role} 沒有資料提交權限。`); return }
    const flowImportId = demoFlow?.speciesId === selectedDemoId ? demoFlow.importId : undefined
    const importId = flowImportId ?? preflight?.import.id
    if (!importId) return
    setBusy(true)
    try {
      const result = await api<ImportResponse>(`/api/v1/imports/${importId}/submit`, { method: 'POST', body: JSON.stringify({ acknowledge_preview: true }), headers: { 'Content-Type': 'application/json' } })
      setPreflight(result)
      setSelectedImport(result)
      updateDemoFlow({ speciesId: selectedDemoId, importId: result.import.id, importStatus: result.import.status, sourceSha256: result.source_provenance.sha256 })
      setMessage(`已提交 ${selectedDemoId} 收件：${result.import.status}；下一步由具備獨立核准權限的角色驗證 manifest。`)
      await refresh()
      await selectImport(result.import.id)
    } catch (error) { setMessage((error as Error).message) } finally { setBusy(false) }
  }

  const downloadDemoCsv = async (speciesId: string) => {
    setBusy(true)
    try {
      const token = await getAccessToken()
      const response = await fetch(`/api/v1/demo/species/${encodeURIComponent(speciesId)}/csv`, { headers: token ? { Authorization: `Bearer ${token}` } : undefined })
      if (!response.ok) throw new Error(`合成資料集下載失敗（HTTP ${response.status}）`)
      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `${speciesId}-synthetic-demo.csv`
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(url)
      setMessage('合成資料集 CSV 已下載；可直接回到資料收件測試完整匯入流程。')
    } catch (error) { setMessage((error as Error).message) } finally { setBusy(false) }
  }

  const downloadObservations = async () => {
    setBusy(true)
    try {
      const token = await getAccessToken()
      const response = await fetch(`/api/v1/observations/export.csv?farm_id=${encodeURIComponent(user.farmId ?? 'SYN-FARM-01')}&qc_status=PASS`, { headers: token ? { Authorization: `Bearer ${token}` } : undefined })
      if (!response.ok) throw new Error(`觀測資料匯出失敗（HTTP ${response.status}）`)
      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `observations-${user.projectId}-pass.csv`
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(url)
      setMessage('QC PASS observation CSV 已產生；內容保留 scope、QC 與來源欄位，不含 raw payload。')
    } catch (error) { setMessage((error as Error).message) } finally { setBusy(false) }
  }

  const createRevision = async (reason: string) => {
    if (!research) return
    if (!hasCapability(user.role, 'jobs')) { setMessage(`角色 ${user.role} 沒有建立研究修訂版本的權限。`); return }
    setBusy(true)
    try {
      await api(`/api/v1/analysis-jobs/${research.job_id}/revisions`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ idempotency_key: `revision-ui-${Date.now()}`, reason }) })
      setMessage('研究修訂版本已建立並送入背景工作；原版本與退回紀錄仍保留。')
      await refresh()
    } catch (error) { setMessage((error as Error).message) } finally { setBusy(false) }
  }

  const statusLabel = useMemo(() => dashboard ? `${dashboard.counts.observations_qc_pass} 筆合格觀測` : '連線檢查中', [dashboard])

  return (
    <main className={`shell ${['運維驗收', '失敗任務', '稽核歷程'].includes(active) ? 'shell-admin' : 'shell-research'}`}>
      <aside className="rail">
        <div className="brand-mark">AQ<span>·</span>LAB</div>
        <div className="brand-caption">SMART AQUACULTURE<br />RESEARCH PLATFORM</div>
        <div className="workspace-switcher"><span>目前工作空間</span><strong>{['運維驗收', '失敗任務', '稽核歷程'].includes(active) ? '平台管理' : '研究工作台'}</strong><small>{user.projectId}</small></div>
        <div className="nav-sections">
          {(() => { let navIndex = 0; return navSections.map((section) => <div className={`nav-section ${section.label === '平台管理' ? 'admin-nav-section' : ''}`} key={section.label}><div className="nav-section-head"><strong>{section.label}</strong><span>{section.hint}</span></div><nav aria-label={section.label}>{section.items.map((item) => { const required = navCapability[item]; const allowed = !required || can(required); const itemIndex = navIndex++; return <button className={`${active === item ? 'nav-item active' : 'nav-item'} ${allowed ? '' : 'is-locked'}`} key={item} onClick={() => setActive(item)} disabled={!allowed} aria-label={`${item}${allowed ? '' : '（權限鎖定）'}`}><span>{String(itemIndex + 1).padStart(2, '0')}</span>{item}{item === '通知中心' && notifications.unread_count > 0 && <b className="nav-badge">{notifications.unread_count}</b>}{!allowed && <small>僅管理員</small>}</button> })}</nav></div>) })()}
        </div>
        <div className="role-card" aria-label="角色權限">
          <div className="panel-kicker">目前角色</div>
          <strong>{roleLabels[user.role] ?? user.role}</strong>
          <small className="role-code">{user.role}</small>
            <div className="capability-list">{(['read', 'import', 'qc', 'jobs', 'freeze', 'admin'] as Capability[]).map((capability) => <span className={can(capability) ? 'capability-chip allowed' : 'capability-chip'} key={capability}>{CAPABILITY_LABELS[capability]}</span>)}</div>
        </div>
        <div className="rail-foot"><span className="pulse" /> 本機測試環境<br /><small>研究結果鎖定</small></div>
      </aside>
      <section className="workspace">
        <header className="topbar">
          <div className="topbar-title"><div className="eyebrow">{['運維驗收', '失敗任務', '稽核歷程'].includes(active) ? '平台管理' : '研究工作台'}</div><h1>{active}</h1><p className="topbar-context">{['運維驗收', '失敗任務', '稽核歷程'].includes(active) ? '服務、背景工作與稽核紀錄' : '資料收件、品質管理與研究結果'}</p></div>
          <div className="header-status"><span className="status-dot" />{statusLabel}<span className="auth-identity">{user.role} · {user.projectId}</span><button className="icon-button" title="重新整理" onClick={() => refresh().catch((error: Error) => setMessage(error.message))}>↻</button><button className="logout-button" onClick={() => { void logout() }}>登出</button></div>
        </header>
        {message && <div className="notice" role="status">{message}<button onClick={() => setMessage('')} aria-label="關閉訊息">×</button></div>}
        {active === '資料收件' ? <div className="content"><IntakeWorkspace dashboard={dashboard} canImport={can('import')} userRole={user.role} file={file} onFileChange={setFile} preflight={preflight} busy={busy} onPreflight={submitImport} onSubmit={confirmImport} onIoT={sendSyntheticIoT} onSelectImport={selectImport} selectedImport={selectedImport} /></div> : active === '品質管理' ? <div className="content"><QualityWorkspace dashboard={dashboard} selectedImport={selectedImport} qcHistory={qcHistory} qualitySummary={qualitySummary} onSelectImport={selectImport} canQC={can('qc')} userRole={user.role} loading={busy} onQcReview={reviewImport} onDownload={downloadObservations} /></div> : active === '時間序列' ? <div className="content"><TimeSeriesWorkspace figure={figure} variable={variable} onVariableChange={setVariable} loading={researchLoading} /></div> : active === '研究工作' ? <div className="content"><ResearchWorkspace jobs={jobs} selectedJobId={selectedJobId} research={research} lifecycle={lifecycle} jobDetail={jobDetail} comparison={comparison} provenance={provenance} downloadAudit={downloadAudit} readiness={readiness} selectionPreview={selectionPreview} snapshotVerification={snapshotVerification} comparisonLoading={comparisonLoading} releaseGate={releaseGate} imports={dashboard?.imports ?? []} snapshots={snapshots} demoCatalog={demoCatalog} selectedDemoId={selectedDemoId} demoFlow={demoFlow} canImport={can('import')} canFreeze={can('freeze')} canJobs={can('jobs')} loading={researchLoading || busy} userId={user.userId} onRefresh={() => refresh().catch((error: Error) => setMessage(error.message))} onSelectJob={selectResearchJob} onCompare={compareResearchRuns} onValidateSelection={validateSelection} onVerifySnapshot={verifySnapshot} onSelectDemo={setSelectedDemoId} onDownloadDemo={downloadDemoCsv} onStartDemoIntake={startDemoIntake} onSubmitDemoIntake={submitDemoIntake} onFlowUpdate={updateDemoFlow} userRole={user.role} onReview={submitReview} onDownload={downloadResearch} onCreateRevision={createRevision} onFreeze={freezeSnapshot} onCreateJob={createAnalysisJob} /></div> : active === '通知中心' ? <div className="content"><NotificationsWorkspace notifications={notifications.notifications} unreadCount={notifications.unread_count} loading={researchLoading} onRefresh={() => refresh().catch((error: Error) => setMessage(error.message))} onRead={(id) => { api(`/api/v1/notifications/${id}/read`, { method: 'POST' }).then(() => refresh()).catch((error: Error) => setMessage(error.message)) }} onOpenResearch={() => setActive('研究工作')} /></div> : active === '運維驗收' ? <div className="content"><OperationsWorkspace operations={operations} loading={researchLoading} onRefresh={() => refresh().catch((error: Error) => setMessage(error.message))} /></div> : active === '失敗任務' ? <div className="content"><DeadLetterWorkspace response={deadLetters} loading={researchLoading || busy} canReconcile={can('admin')} onRefresh={() => refresh().catch((error: Error) => setMessage(error.message))} onReconcile={() => void reconcileOperations()} /></div> : active === '稽核歷程' ? <div className="content"><AuditWorkspace response={audit} integrity={auditIntegrity} loading={auditLoading} onRefresh={() => void loadAudit()} /></div> : <div className="content"><OverviewWorkspace dashboard={dashboard} figure={figure} variable={variable} onVariableChange={setVariable} canImport={can('import')} userRole={user.role} file={file} onFileChange={setFile} preflight={preflight} busy={busy} onPreflight={submitImport} onSubmit={confirmImport} onIoT={sendSyntheticIoT} onNavigate={setActive} research={research} /></div>}
        <footer className="footer"><span>智慧水產養殖科研與風險預測平台 · 本機測試資料</span><span>研究引擎以唯讀方式保留 · <a href="/api/docs" target="_blank" rel="noreferrer">API 文件 ↗</a></span></footer>
      </section>
    </main>
  )
}

function AuthenticatedApp() {
  const { status: authStatus, user, error: authError, login, logout } = useAuth()
  if (authStatus !== 'authenticated' || !user) return <AuthScreen status={authStatus} error={authError} onLogin={() => { void login() }} />
  return <AuthenticatedWorkspace user={user} logout={logout} />
}

export default function App() {
  return <AuthProvider><AuthenticatedApp /></AuthProvider>
}
