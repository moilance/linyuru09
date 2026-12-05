# P6.3 PI 審查歷程、修訂版本與 runtime 驗收

日期：2026-12-05  
範圍：PI RETURN 歷程、analysis job revision link、PostgreSQL RLS、RabbitMQ／Celery、scheduler／watchdog

## P6.3 功能

- `analysis_jobs.revision_of_job_id` 將新版本關聯至上一個研究工作。
- `revision_no` 與 `revision_note` 保存版本序號與修訂理由；原 job、原結果與 PI 決策不覆寫。
- 只有已驗證、已被 PI `RETURN` 的草稿可以建立修訂版本。
- 同一退回版本只允許一個直接子版本；重複 idempotency key 仍具冪等性。
- `GET /api/v1/analysis-jobs/{job_id}/history` 回傳 root、current、版本鏈、每版審查決策與 `LOCKED` 狀態。
- React 研究頁顯示版本歷程、PI 決策、snapshot、建立者與修訂理由；退回版本可由具 jobs capability 的角色建立下一版。
- CSV／PDF 草稿增加 `revision_no`、`revision_of_job_id`、`revision_note` provenance 欄位。

## 本機 runtime 環境

- Docker Desktop：已啟動。
- PostgreSQL 16：container healthy，`127.0.0.1:5432` 可連線。
- RabbitMQ 3.13：container healthy，`127.0.0.1:5672` 可連線。
- API 使用非 superuser runtime role `aqua_app`。
- 本次使用本機 synthetic headers 驗證 scope；沒有宣稱正式雲端 OIDC 或正式科研發布。

## 實機證據

1. Alembic：`0004_p6_notifications -> 0005_p6_review_decisions -> 0006_p6_revision_links` 成功；目前 `0006_p6_revision_links`。
2. PostgreSQL RLS：`analysis_jobs`、`notifications`、`review_decisions` 均為 `relrowsecurity=true`、`relforcerowsecurity=true`。
3. Celery worker：實際連線 `amqp://...@127.0.0.1:5672//` 並進入 `ready`。
4. 建立修訂版本時 API 回傳：`worker=CELERY_CONNECTED`、outbox `dispatched=1`、`pending=0`。
5. 實際版本鏈：
   - revision 1：PI `RETURN`，狀態 `SUCCEEDED`。
   - revision 2：`revision_of_job_id` 指向 revision 1，經 Celery 執行至 `SUCCEEDED`。
   - revision 2：PI `APPROVE`；歷程仍為 `LOCKED`。
6. PostgreSQL runtime RLS 查詢：同 project review rows `2`；`OTHER-PROJECT` review rows `0`。
7. 跨 project history API：HTTP `404`。
8. CSV：UTF-8 BOM、`LOCKED`、`revision_of_job_id` 均存在。
9. PDF：PDF 1.4、`RELEASE LOCKED` 存在。
10. scheduler tick：`LEADER_ACTIVE`、`pending=0`、`failed_attempts=0`。
11. watchdog tick：`OK`、`scanned=4`、`stale_failed=0`。

## 自動化測試

- P6.3 revision API test：4 passed。
- 後端完整回歸：35 passed。
- 前端 Vitest：5 passed。
- TypeScript／Vite production build：passed。
- SQLite migration regression：`0006_p6_revision_links (head)`。

## 研究放行邊界

版本鏈與 PI 審查歷程已可追溯，但目前所有結果仍是 `SYNTHETIC_ONLY`，`scientific_release=false`、`prediction_release=false`，release state 維持 `LOCKED`；本階段沒有把 PI `APPROVE` 解讀為正式科研發布。
