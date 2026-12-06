# 本機 PostgreSQL／RabbitMQ／Celery runtime 驗收（2026-12-06）

## 範圍

本次是零付費、本機 Docker Desktop 驗收，不是正式雲端部署驗收。研究資料與研究輸出均維持 `SYNTHETIC_ONLY`，不得作為正式科研結論、風險警示或管理建議發布。

基線為最新 `main` 的 P0–P7 平台程式；正式 IdP、Secret Manager、加密異地備份與正式資料切換仍未配置。

## 服務狀態

Docker Desktop Engine 顯示 running，既有 `researchplateform` compose stack 的服務均為 healthy：

- PostgreSQL 16：`127.0.0.1:5432`
- RabbitMQ 3.13 management：`127.0.0.1:5672`／`15672`
- Keycloak local OIDC：`127.0.0.1:8080`

Keycloak realm discovery：PASS。未把本機測試帳密或密鑰寫入本文件或 repository。

## Migration 與 RLS

- Alembic revision：`0006_p6_revision_links`。
- PostgreSQL runtime role：`aqua_app`。
- `aqua_app`：`rolsuper=false`、`rolbypassrls=false`。
- project-scoped tables 的 `relrowsecurity=true`、`relforcerowsecurity=true` 已確認，包含 `projects`、`farms`、`ponds`、`cycles`、`studies`、`devices`、`source_artifacts`、`import_batches`、`observations`、`qc_flags`、`dataset_snapshots`、`analysis_jobs`、`notifications`、`review_decisions`。

以兩個本機合成 project ID 執行 runtime negative test：

```text
visible_projects = [目前 project]
cross_project_hidden = true
cross_project_insert_denied = true
cross_project_update_rows = 0
cross_project_delete_rows = 0
```

結果：PASS。查詢只能看見目前 project；跨 project INSERT 被 PostgreSQL RLS 拒絕，UPDATE／DELETE 均為 0 rows。

## RabbitMQ／Celery 分散式任務

- RabbitMQ diagnostics ping：PASS。
- Celery `inspect ping`：PASS，`1 node online`、`pong`。
- API 建立合成 `biostatistics` job：`worker=CELERY_CONNECTED`。
- database outbox：`DISPATCHED`，`pending=0`，`failed_attempts=0`。
- Celery worker：PASS；job 狀態由 `QUEUED` → `SUCCEEDED`。
- `job_attempts.worker_id`：`celery:<task-id>`，`status=SUCCEEDED`。
- 研究結果透過 API 讀回：PASS；包含驗證資訊與 Plotly figure payload。

研究輸出安全斷言：

```text
origin = SYNTHETIC_ONLY
scientific_release = false
prediction_release = false
release_gate.can_publish = false
release_gate.release_state = LOCKED
```

## Scheduler／watchdog

- scheduler `--once --force`：`LEADER_ACTIVE`、`inspected=0`、`pending=0`、`failed_attempts=0`。
- watchdog `--once --timeout 1`：`OK`、`stale_failed=0`。

## P7 發布閘門

本機 `run_p7_preflight.py --json` 仍為預期的 `BLOCKED`，共 15 個正式部署阻擋條件，且 `release_mutation=disabled_in_p7`。這不是 runtime 失敗，而是平台的 fail-closed 設計：本機合成資料、local credentials、非正式 OIDC／Secret Manager 與未完成正式備份／監控證據不得解除發布鎖。

## 結論

本次本機 runtime acceptance：**PASS（本機測試範圍）**。

本次未宣稱：正式雲端 OIDC、AWS Secret Manager、正式資料集科研放行、MQTT broker、異地加密備份還原、正式監控告警或正式發布資格。

