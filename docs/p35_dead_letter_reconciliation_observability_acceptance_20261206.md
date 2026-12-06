# P35 dead-letter、失敗 reconciliation 與背景工作可觀測性驗收

- 日期：2026-12-06（Asia/Taipei）
- 階段：P35
- 資料狀態：`SYNTHETIC_ONLY`
- 發布狀態：`LOCKED`
- 目標：讓不可安全重試的背景工作進入 durable quarantine，並能由 reconciliation 檢查投遞、worker、watchdog 與資料庫狀態是否一致。

## 本階段完成

1. 新增 `job_dead_letters` project-scoped 表與 Alembic migration `0009_p35_dead_letters`。
   - `OPEN`：等待運維／研究負責人檢視。
   - `REQUEUED`：reconciliation 確認工作仍為 `QUEUED` 且 outbox 可重新投遞。
   - `RESOLVED`：工作後續已達成一致的終端狀態，或已確認為孤兒紀錄。
   - 同一 `job_id` 只有一筆 dead-letter，建立通知與稽核事件具冪等性。
2. outbox dispatch 達到 `P35_MAX_DISPATCH_ATTEMPTS`（預設 5、上限 20）後：
   - `job_outbox=FAILED_STALE`、`analysis_job=FAILED`。
   - 建立 `OUTBOX_DISPATCH` dead-letter、`JOB_FAILED`／`JOB_DEAD_LETTER` 通知與稽核事件。
3. Celery retry exhaustion 與 watchdog stale heartbeat 都建立對應來源的 dead-letter，並維持失敗結果不可發布。
4. 新增 `reconcile_failed_jobs()` 與 `run_p35_reconciliation.py`。
   - 只修復資料庫狀態、確認孤兒／重入列一致性，不重跑研究引擎，也不產生科研結論。
   - `POST /api/v1/operations/reconcile` 僅允許 `system_admin`；`GET /api/v1/operations/dead-letters` 依 project scope 唯讀。
5. 擴充 Prometheus 指標：
   - `aqua_worker_events_total{event}`
   - `aqua_open_dead_letters`
   - `aqua_outbox_backlog`
   - 保留既有 HTTP latency、status 與 `aqua_scientific_release_lock`。

## 驗收範圍

| 範圍 | 結果 | 判定 |
|---|---|---|
| P35 targeted | `PYTHONPATH=. ./.venv/bin/pytest -q tests_p35` → `4 passed, 2 warnings` | PASS |
| P3／P18／P34 regression | 同一全量命令內通過 | PASS |
| 全後端 regression | `PYTHONPATH=. ./.venv/bin/pytest -q` → `226 passed, 26 warnings` | PASS |
| React unit | `npm run test -- --run` → `2 files / 5 tests passed` | PASS |
| React production build | `npm run build` → Vite build success | PASS |
| SQLite migration | `alembic upgrade head` → `0009_p35_dead_letters` | PASS |
| Reconciliation CLI | `run_p35_reconciliation.py --project-id SYNTHETIC-PROJECT` → `status=OK`, all counters 0 on empty fixture | PASS |
| Chromium／CI | PR #37 run #306 成功；合併後 `main` run #307 成功 | PASS |

## 發布與研究邊界

- 所有 dead-letter、reconciliation 與 metrics 只描述工程運作狀態。
- 不把失敗任務、重試次數或合成資料轉成風險預測、模型效能或養殖管理建議。
- `scientific_release=false`、`prediction_release=false`、`release_state=LOCKED` 維持不變。
- 本階段不宣稱正式雲端 on-call、正式 Secret Manager 或 production broker 已完成驗收。
