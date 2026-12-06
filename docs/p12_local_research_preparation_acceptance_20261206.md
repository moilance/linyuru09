# P12 本機科研資料準備與背景工作驗收證據

- 驗收日期：2026-12-06（Asia/Taipei）
- 基線：`main` PR #13 合併提交 `52bd9e68a085dbfe927dbb61af18091ad48ece5c`
- 執行環境：本機 FastAPI、SQLite local runtime、RabbitMQ broker seam、Keycloak、Vite、Chromium；零付費
- 資料狀態：合成資料與虛構設備；`SYNTHETIC_ONLY=true`
- 發布狀態：`release_state=LOCKED`、`scientific_release=false`、`prediction_release=false`

## P12 實作範圍

1. 新增 `GET /api/v1/snapshots`，只回傳目前 project scope 的 immutable snapshot。
2. React「研究工作」頁新增研究準備控制台：從 API 選擇 `QC_PASS` 批次、建立 `FROZEN` snapshot、選擇研究類型並送入 durable analysis job queue。
3. Snapshot manifest 顯示 observation count、manifest SHA-256、建立者與狀態；研究工作回應保留 worker／queue 狀態，HTTP request 不直接執行科研引擎。
4. Dashboard 批次資料補回來源檔名，讓跨角色的研究準備流程能以實際 source artifact 辨識批次。
5. P12 瀏覽器測試使用動態唯一檔名，避免 desktop／mobile 平行測試或重跑污染 dedupe 流程。

## 實際驗收結果

### Schema / runtime

本機既有 SQLite runtime 缺少 `analysis_jobs.revision_of_job_id` 等 P6 欄位；依既有 migration 規格執行：

```text
alembic stamp 0005_p6_review_decisions
alembic upgrade head
0006_p6_revision_links applied
```

沒有刪除資料；重啟 API 後 `/api/v1/analysis-jobs`、`/api/v1/snapshots`、`/api/v1/operations/status` 均正常回應。

### Frontend / backend

```text
npm run test -- --run
Test Files  2 passed (2)
Tests       5 passed (5)

npm run build
✓ built successfully

.venv/bin/pytest -q tests_p1 tests_p2 tests_p3 tests_p4 tests_p6 tests_p7
40 passed, 2 warnings in 50.70s
```

Build 僅有既有 Plotly bundle 超過 500 kB 的非阻斷警告；後端只有 FastAPI `on_event` deprecation warning。

### Chromium browser acceptance

```text
AQUA_E2E_FIXTURE_FILE=storage/local_test_fixtures/role-fixtures.json npm run test:e2e
16 passed (18.0s)
```

涵蓋 desktop Chrome 與 mobile Chromium：

- 六角色權限隔離與手機版無水平溢位。
- Importer CSV Preflight → `QC_PASS` → SHA-256／原始來源 → IoT `ACCEPTED` → QC detail → PostgreSQL observation query Plotly。
- Importer 建立批次後登出，PI 重新登入並由 API 讀取該 project 的 QC_PASS 批次。
- PI 建立 `FROZEN` snapshot，確認 manifest observation count 與 SHA-256。
- PI 選擇 `biostatistics`，送入背景工作並收到 queued／worker 狀態；前台仍顯示 `LOCKED`。
- 研究準備頁沒有發布或解鎖控制；沒有把合成資料當成正式科研結果。

## 問題與修正

第一輪 P12 實機驗收發現本機 SQLite 沒有套用已存在的 P6 revision migration，導致所有 `/analysis-jobs` 查詢在 runtime 回 500；補跑 Alembic `0006_p6_revision_links` 後恢復。第二輪發現 dashboard 批次 contract 未回傳來源檔名，修正 API 並補測試。最後以唯一測試檔名重跑，完整 16/16 通過。

## 科研發布限制

P12 只完成「合格資料 → immutable snapshot → durable analysis job」的研究準備流程。背景 worker、原始科研引擎、model card、驗證狀態與 P7 發布閘門仍遵守既有規格；沒有新增發布 mutation，也沒有解除 `SYNTHETIC_ONLY`／`LOCKED`。
