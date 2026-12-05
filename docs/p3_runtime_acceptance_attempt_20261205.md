# P3 實機 Runtime 驗收嘗試（2026-12-05）

## 結論

本次紀錄的初始探測未能完成 PostgreSQL／RabbitMQ 實機驗收。後續已安裝並啟動 Docker Desktop、啟動兩個容器，migration 與 RabbitMQ diagnostics 已通過；原本的 RLS runtime 測試則發現 compose 的 `aqua` 是 superuser/table owner，會繞過 RLS。修正已加入 `0003_p3_runtime_role` 與 PostgreSQL 模式不自動執行 DDL，正式隔離驗收待修正 migration 套用後重跑。以下項目目前保持 **BLOCKED / NOT RUN**，不視為通過：

- PostgreSQL migration：`0001`、`0002` 已建立；`0003` runtime role 修正尚待套用。
- RabbitMQ broker handshake：容器 healthcheck 已通過；Celery worker ping 與分散式任務尚待執行。
- Celery worker 分散式任務：未啟動 worker，未執行跨程序任務。
- PostgreSQL RLS runtime：初次使用 superuser 測試證實會繞過 RLS；已阻止直接宣稱通過。

科研結果的 `SYNTHETIC_ONLY` 與不可發布鎖定未解除；本次沒有產生或發布真實科研結論。

## 追加發現與修正

第一次 migration 後查得 `aqua` 具有 `rolsuper=true`、`rolbypassrls=true` 且是 project table owner；以該帳號測試會同時讀到 `P3-RLS-A` 與 `P3-RLS-B`。這不是 RLS 通過證據。已新增：

- `0003_p3_runtime_role`：建立 `aqua_app` 非 superuser／`NOBYPASSRLS` runtime role、授予必要 DML、強制 project tables RLS。
- `backend/p1/db.py`：PostgreSQL schema 改由 Alembic 管理；API/Celery runtime 不再以 `create_all()` 執行 DDL。
- synthetic seed：僅限啟動時的 server-created fixture transaction 使用 `app.is_worker=true`；一般 API request 維持 project-scoped RLS。
- transaction context：加入 SQLAlchemy `after_begin` hook，讓 worker 多次 commit 後仍重新套用 transaction-local RLS context。

## 環境盤點證據

在專案根目錄執行：

```text
docker --version                       -> command not found
docker compose version                 -> command not found
/Applications/Docker.app              -> absent
psql / pg_isready / rabbitmqctl        -> not found
lsof :5432                             -> no listener
lsof :5672                             -> no listener
```

## 實際連線探測

### PostgreSQL migration

```sh
DATABASE_URL=postgresql+psycopg://<user>:<password>@127.0.0.1:5432/aqua_research \
  ./.venv/bin/alembic upgrade head
```

結果：`psycopg.OperationalError: connection to server at "127.0.0.1", port 5432 failed: connection refused`。

### RabbitMQ／Celery handshake

```sh
CELERY_BROKER_URL=amqp://<user>:<password>@127.0.0.1:5672// \
  ./.venv/bin/celery -A backend.p3_celery.celery_app inspect ping --timeout=2
```

結果：`kombu.exceptions.OperationalError: [Errno 61] Connection refused`。

## 後續實機驗收順序

服務可用後，依序執行：

1. `docker compose -f docker-compose.p2.yml up -d postgres rabbitmq`，或提供等效外部連線設定。
2. 設定 production `DATABASE_URL`、`CELERY_BROKER_URL`、`CELERY_RESULT_BACKEND`、`SYNTHETIC_MODE=false` 與 `AUTH_MODE=jwt_hs256`。
3. 執行 `./.venv/bin/alembic upgrade head`，確認 `0002_p3_infrastructure` 與 PostgreSQL RLS policy 成功建立。
4. 啟動 API、Celery worker、scheduler、watchdog，執行 broker handshake 與 worker ping。
5. 以兩個不同 `project_id` 的正式 Bearer token 建立資料與 analysis job，驗證 RLS 不可跨 project 讀取或修改。
6. 以合成 job 驗證 outbox dispatch、Celery 分散式執行、attempt heartbeat、watchdog stale fail-closed；結果仍必須標記不可發布。

操作指令詳見 [`p3_infrastructure_runbook.md`](p3_infrastructure_runbook.md)。

## 2026-12-05 實機驗收結果（追加）

### 服務與 migration

- 已安裝並啟動 `/Applications/Docker.app`，Docker Engine `29.10.1`、Docker Desktop `4.101.0`。
- `postgres:16-alpine` 與 `rabbitmq:3.13-management-alpine` 均為 `healthy`。
- PostgreSQL migration `0001_p1_intake`、`0002_p3_infrastructure`、`0003_p3_runtime_role` 均成功。
- RabbitMQ `rabbitmq-diagnostics -q ping`：`Ping succeeded`。
- `aqua_app`：`rolsuper=false`、`rolbypassrls=false`；project tables `relrowsecurity=true`、`relforcerowsecurity=true`。

### RLS runtime 隔離

以 `aqua_app`、`app.project_id=P3-RLS-A2`、`app.is_worker=false` 實測：

- 讀取 `P3-RLS-*` 僅回傳 `P3-RLS-A2`。
- INSERT `P3-RLS-B3` 被 PostgreSQL 拒絕：`new row violates row-level security policy`。
- UPDATE／DELETE `P3-RLS-B2` 均為 `0` 筆。
- 使用 `P3-RLS-A2` JWT 讀取 `SYNTHETIC-PROJECT` job，API 回傳 `404`。

### Celery／API 分散式任務

- Celery worker log：`Connected to amqp://...@127.0.0.1:5672//`，`ready`。
- `celery inspect ping`：`1 node online`。
- API 建立 job 時：`worker=CELERY_CONNECTED`、`dispatched=1`、`pending=0`，並明確回覆 HTTP request 不執行研究運算。
- 修正後 job：`job_b9073d4bba5845c7b687a0687624f209`。
- PostgreSQL job 狀態：`SUCCEEDED`；outbox：`DISPATCHED`；attempt：`SUCCEEDED`；worker id 為 `celery:<task-id>`。
- API research output：`origin=SYNTHETIC_ONLY`、`scientific_release=false`、`prediction_release=false`、18 model cards、54 metrics、1 個 Plotly trace。
- verifier：`database_integrity=ok`、`checked_output_files=24`、`max_absolute_probability_reconstruction_error=2.1094237467877974e-15`。

第一筆 job 曾因 RLS transaction-local context 在 commit 後失效而 fail-closed；錯誤已保留於 job／attempt／outbox，並以 `after_begin` hook 修正後重跑成功。這次發現沒有被掩蓋，也沒有覆寫既有輸出。

### scheduler／watchdog／回歸測試

- PostgreSQL-backed scheduler：`LEADER_ACTIVE`、`pending=0`、`failed_attempts=0`。
- PostgreSQL-backed watchdog：`scanned=2`、`stale_failed=0`。
- Python regression：`17 passed, 2 warnings`；僅有 FastAPI `on_event` deprecation warnings。

本地 Docker 實機驗收已完成；科研結果仍僅為合成資料工程驗證，沒有解除不可發布鎖定。正式部署仍須替換 compose dev credentials、使用 secret manager，並接上正式 IdP／JWT 簽發流程。
