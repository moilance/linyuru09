# P6 工作通知中心與研究草稿驗收（2026-12-05）

本階段以主提示詞未完成的進度／通知要求為切片，建立資料庫通知中心。通知只提供目前 project scope 的背景工作狀態，不代表科研成果已發布。

## 已完成

- `notifications` SQLAlchemy model 與 Alembic `0004_p6_notifications`。
- PostgreSQL notifications table 的 project RLS、`FORCE ROW LEVEL SECURITY` 與 runtime role DML grant。
- `POST /api/v1/analysis-jobs` 受理時寫入 `JOB_ACCEPTED`。
- P2 worker 在成功驗證時寫入 `JOB_DRAFT_READY`，標題為「可供檢查的研究草稿」。
- P2 worker 失敗時寫入 `JOB_FAILED`；失敗訊息不直接暴露原始 payload。
- `GET /api/v1/notifications` 支援 project scope、未讀篩選與數量。
- `POST /api/v1/notifications/{id}/read` 支援同 scope 的已讀更新；跨 project 回傳 404。
- React 前台新增「通知中心」、未讀數、研究草稿入口與空狀態；所有內容由 API 回傳，不使用前端硬編碼通知資料。
- 六角色的 desktop／iPhone 13 E2E 覆蓋通知中心，維持人工匯入權限隔離。

## 本機 PostgreSQL／Celery 實機證據

使用本機 Docker PostgreSQL、RabbitMQ、Keycloak；沒有使用付費雲端服務。

1. Alembic 已由 `0003_p3_runtime_role` 升到 `0004_p6_notifications`。
2. PostgreSQL 查詢確認 notifications table：`relrowsecurity=true`、`relforcerowsecurity=true`。
3. OIDC analyst 建立 frozen synthetic job：API 回傳 `CELERY_CONNECTED`、outbox `DISPATCHED=1`、`pending=0`。
4. Celery worker 將 job 從 `QUEUED` 執行至 `SUCCEEDED`。
5. 同一 job 的通知中心實際回傳：
   - `JOB_ACCEPTED`：`QUEUED`、`PENDING_BACKGROUND_WORK`、`LOCKED`
   - `JOB_DRAFT_READY`：`SUCCEEDED`、`DRAFT_PENDING_PI_REVIEW`、`SYNTHETIC_ONLY`、`LOCKED`
6. OIDC analyst 將草稿通知標記 `READ` 成功；OTHER-PROJECT viewer 對同一通知取得 HTTP 404。
7. runtime role 的 RLS 查詢：`SYNTHETIC-PROJECT=2`、`OTHER-PROJECT=0`。

## 測試證據

- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q tests tests_p1 tests_p2 tests_p3 tests_p4 tests_p6` → **31 passed**。
- `npm --prefix frontend run test -- --run` → **5 passed**。
- `npm --prefix frontend run build` → 通過；保留既有 Plotly bundle size warning，沒有阻斷錯誤。
- `npm --prefix frontend run test:e2e` → **12 passed**（六角色 desktop／mobile）。
- `git diff --check` → 通過。

## 科研狀態與未完成邊界

- 所有輸出仍為 `SYNTHETIC_ONLY`。
- `scientific_release=false`、`prediction_release=false`、release state `LOCKED`。
- 通知顯示的是待 PI 檢查的研究草稿，不宣稱正式科研發布或養殖預警。
- PI review／release、PDF／CSV 報告下載、SSE 即時進度仍需後續 P6/P7 切片；本階段沒有把它們標為已完成。
