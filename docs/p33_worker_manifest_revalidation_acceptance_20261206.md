# P33 worker manifest revalidation acceptance

日期：2026-12-06（Asia/Taipei）  
階段：P33 background worker 執行前第二次 snapshot manifest 驗證  
資料狀態：`SYNTHETIC_ONLY`；`scientific_release=false`；`prediction_release=false`；`release_state=LOCKED`

## 本階段完成內容

- 將 P32 manifest verifier 抽至 `backend/p1/snapshot_integrity.py`，API、研究工作建立與 worker admission 共用同一份伺服器端檢查。
- worker claim 後、建立科研 subprocess 前強制重新驗證 snapshot manifest。
- 排隊期間 snapshot 被竄改時，worker fail-closed：不建立研究輸出、不執行科研引擎，研究工作改為 `FAILED`。
- 阻擋時寫入 `ANALYSIS_JOB_BLOCKED_WORKER_MANIFEST_INTEGRITY`、`ANALYSIS_JOB_FAILED` 與 `JOB_FAILED` notification。
- 驗證通過時寫入 `SNAPSHOT_MANIFEST_REVALIDATED_BEFORE_EXECUTION`，再執行原有 allowlisted synthetic engine。
- Celery task 透過既有 `run_job_once` 路徑自動取得相同 worker admission gate。
- 既有 P2/P18 worker fixture 已補成可追溯 artifact／import／observation manifest，未放寬驗證條件。

## 驗收證據

| 檢查 | 結果 |
|---|---:|
| `PYTHONPATH=. ./.venv/bin/pytest -q tests_p33 tests_p2 tests_p18 tests_p30 tests_p32` | **14 passed** |
| `PYTHONPATH=. ./.venv/bin/pytest -q` | **218 passed, 26 warnings**（96.02 秒） |
| `npm run test -- --run` | **5 passed** |
| `npm run build` | **成功**（Vite 6.4.6；僅有既有 bundle size warning） |
| worker tamper path | **阻擋**；無研究輸出；稽核與失敗通知存在 |
| worker PASS path | **通過**；先記錄 revalidation PASS，再完成 synthetic engine |
| P32 API gate regression | 通過；建立前 PASS／BLOCKED／跨 project 404 均維持 |

## 未宣稱事項

本證據只證明本機測試與合成資料 worker admission 行為，不代表正式 PostgreSQL／RabbitMQ／雲端 IdP 或正式科研資料已驗收。研究結果仍不可直接發布。
