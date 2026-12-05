# P3 infrastructure runbook

## 1. 啟動 PostgreSQL 與 RabbitMQ

```sh
export POSTGRES_PASSWORD='<local-runtime-password>'
export RABBITMQ_DEFAULT_PASS="$POSTGRES_PASSWORD"
docker compose -f docker-compose.p2.yml up -d postgres rabbitmq
docker compose -f docker-compose.p2.yml ps
```

## 2. 套用 schema 與 RLS

```sh
export DATABASE_URL=postgresql+psycopg://aqua:<migration-password>@127.0.0.1:5432/aqua_research
export POSTGRES_RUNTIME_ROLE=aqua_app
export POSTGRES_RUNTIME_PASSWORD='<runtime-secret-from-secret-manager>'
./.venv/bin/alembic upgrade head
```

`0002_p3_infrastructure` 會新增 `job_outbox`、`scheduler_leases`、`job_attempts`，並對 project-scoped tables 開啟 RLS；`0003_p3_runtime_role` 會建立不可繞過 RLS 的非 superuser runtime role。`aqua` 僅供 migration 使用，API/Celery 的 `DATABASE_URL` 必須改用 `aqua_app`。API request 會把 `app.project_id` 與 `app.is_worker=false` 設到當前 PostgreSQL transaction；Celery worker 使用 `app.is_worker=true`。

## 3. 正式權限模式

部署時必須設定：

```sh
export SYNTHETIC_MODE=false
export AUTH_MODE=jwt_hs256
export JWT_HS256_SECRET='<random-secret-from-secret-manager>'
export JWT_ISSUER=aqua-research-platform
export JWT_AUDIENCE=aqua-research-api
export DATABASE_URL=postgresql+psycopg://aqua_app:<runtime-secret>@127.0.0.1:5432/aqua_research
```

Bearer token 的 `project_id` 與可選 `farm_id` 是 server-side scope；不能由一般 header 覆寫。角色能力仍由 `viewer/importer/qc_reviewer/analyst/pi/system_admin` allow-list 控制。

## 4. 啟動 API、Celery worker、scheduler、watchdog

```sh
./.venv/bin/python run_p1.py
./.venv/bin/celery -A backend.p3_celery.celery_app worker --loglevel=INFO --queues=aqua-research --concurrency=1
P3_SCHEDULER_ENABLED=true ./.venv/bin/python run_p3_scheduler.py
./.venv/bin/python run_p3_watchdog.py
```

API 建立 analysis job 時只寫入 `analysis_jobs` 與 `job_outbox`，再嘗試投遞 Celery。RabbitMQ 暫時不可用時，outbox 留在 `PENDING`，scheduler 會重試，HTTP request 不會直接執行研究。

## 5. 故障處理

- `PENDING`：broker 尚未可用或暫時投遞失敗；保留 `last_error` 與 attempt count。
- `RUNNING` heartbeat timeout：watchdog 將 job fail-closed 為 `FAILED`，不覆寫既有 output，也不自動產生科研結論。
- `SUCCEEDED`：仍須檢查 `SYNTHETIC_ONLY` 與 release flags；worker 不得自行放行正式模型、警示或控制動作。
- scheduler lease：只有持有未過期 `analysis-scheduler` lease 的 instance 可以 dispatch outbox。
