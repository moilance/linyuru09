# P3 基礎設施與正式權限隔離證據

本階段完成可部署的 PostgreSQL／RabbitMQ／Celery／scheduler／watchdog 接縫、RLS runtime role 與 PostgreSQL RLS migration。HS256 僅保留給合成測試，P4 production 已改為 OIDC＋Secret Manager。所有研究輸出仍維持 `SYNTHETIC_ONLY`、`scientific_release=false`、`prediction_release=false`。

## 已完成

- `docker-compose.p2.yml`：PostgreSQL 16、RabbitMQ 3.13 management、healthcheck 與持久化 volume。
- `requirements-p2.txt`：Celery 5.4.0、APScheduler 3.10.4。
- `job_outbox`：analysis job 先寫入資料庫，再由 scheduler／reconciler 投遞 broker；broker 不可用時保持 `PENDING`，不在 HTTP request 執行研究。
- `scheduler_leases`：以資料庫 row lock 與 lease time 保證單一 scheduler leader。
- `job_attempts`：保存 worker、attempt、heartbeat、完成狀態與錯誤。
- `run_p3_scheduler.py`：可用 `--once` 或長駐模式處理 outbox。
- `run_p3_watchdog.py`：偵測 heartbeat timeout，fail-closed 為 `FAILED` 並保留錯誤，不自動偽造或重跑研究結果。
- `0003_p3_runtime_role`：建立 `aqua_app` 非 superuser／`NOBYPASSRLS` runtime role，避免 table owner 繞過 RLS。
- PostgreSQL migration `0002_p3_infrastructure`：新增控制表與 project-scoped RLS policy；SQLite fallback 只建立控制表，不宣稱 RLS 已驗證。

## 測試結果

```text
PYTHONDONTWRITEBYTECODE=1 ./.venv/bin/python -m pytest -q tests tests_p1 tests_p2 tests_p3
17 passed, 2 warnings in 29.57s

DATABASE_URL=sqlite:////private/tmp/aqua_p3_migration.sqlite3 ./.venv/bin/alembic upgrade head
exit 0; 0001_p1_intake → 0002_p3_infrastructure

P3 scheduler smoke (--once --force)
{"status":"LEADER_ACTIVE","leader":true,"inspected":0,"dispatched":0,"pending":0,"failed_attempts":0,"celery_available":true}

P3 watchdog smoke (--once --timeout 1)
{"status":"OK","scanned":0,"stale_failed":0,"timeout_seconds":1}

pip check
No broken requirements found
```

初始 fallback API health 曾回報：

```json
{
  "stage": "P3_INFRASTRUCTURE",
  "database_mode": "sqlite-test-fallback",
  "celery_connected": false,
  "celery_dependency_available": true,
  "outbox_enabled": true,
  "request_handlers_execute_research": false
}
```

## 初始阻塞（已解除）

初始探測時沒有 Docker 與可用 service，該阻塞已由 Docker Desktop 安裝及 Compose 啟動解除。實機結果與 RLS／Celery／watchdog 證據集中於 [docs/p3_runtime_acceptance_attempt_20261205.md](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p3_runtime_acceptance_attempt_20261205.md)。
