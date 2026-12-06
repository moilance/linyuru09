# P13 本機獨立 worker 與研究結果回寫驗收證據

- 驗收日期：2026-12-06（Asia/Taipei）
- `main` 基線：PR #14 squash merge `eb6b19d82eafdfdacb93a89d92dd2170f0e53332`
- 執行環境：本機 FastAPI、SQLite local runtime、RabbitMQ seam、Keycloak、Vite、Chromium；零付費
- 資料狀態：合成資料與虛構設備；`SYNTHETIC_ONLY=true`
- 發布狀態：`release_state=LOCKED`、`scientific_release=false`、`prediction_release=false`

## P13 實作

1. React 研究準備頁將分析工作參數改為既有 P2 白名單 `engine_mode=demo`，避免把 `fixture` 送入實際 worker 後被安全閘門拒絕。
2. 研究頁保留 durable queue 與獨立程序邊界；HTTP request 只建立 job，不在 API request handler 執行研究引擎。
3. 新增 Chromium 驗收 `frontend/e2e/research-worker-result.spec.ts`：
   - importer 上傳唯一合成 CSV 並提交 `QC_PASS`；
   - PI 建立 `FROZEN` snapshot 並送入背景研究工作；
   - 測試以獨立 `.venv/bin/python run_p2_worker.py --job-id <job_id>` 執行工作；
   - API 從 SQLite 讀回 worker 寫入的 `SUCCEEDED`、verifier、model cards、metrics 與 Plotly figure；
   - React 顯示實際研究輸出與 `JOB_DRAFT_READY` 通知；
   - 研究輸出仍顯示 `SYNTHETIC_ONLY` 與 `LOCKED`。
4. Playwright 設為單 worker，避免桌機／手機專案在共用本機 SQLite runtime 時同時操作相同 project scope，並保留兩種 viewport 的驗收覆蓋。

## 實際驗收結果

### Frontend

```text
npm run test -- --run
Test Files  2 passed (2)
Tests       5 passed (5)

npm run build
✓ built successfully

npm run test:e2e -- research-worker-result.spec.ts
Running 2 tests using 1 worker
2 passed (31.2s)

npm run test:e2e
Running 18 tests using 1 worker
18 passed (1.2m)
```

P13 專用測試在 Chrome desktop 與 mobile Chromium 均通過；完整回歸涵蓋六角色權限隔離、手機版無水平溢位、資料收件、QC、Plotly、P12 snapshot 與 P13 worker 結果鏈路。

### Backend

```text
PYTHONPATH=. .venv/bin/python -m pytest -q tests tests_p1 tests_p2 tests_p3 tests_p4 tests_p6 tests_p7
43 passed, 2 warnings in 51.92s
```

警告只有既有 FastAPI `on_event` deprecation，不影響本次驗收。

## 研究與發布限制

本階段證明的是本機「入列 → 獨立 worker → verifier → database result_json → API → React」工程鏈路，不代表正式資料或正式模型效能。P13 沒有新增發布 mutation、沒有解除 P7 read-only release gate，也沒有把合成結果當作可發布科研成果。

正式 PostgreSQL／RabbitMQ 分散式 runtime、正式 IdP、Secret Manager 與雲端備份仍須在有正式服務設定時另行驗收。
