# 背景研究工作與排程設計（P3 infrastructure seam）

## P1 已做的安全邊界

`POST /api/v1/analysis-jobs` 只接受白名單的 `biostatistics`、`evolution`、`ml` 類型，要求已凍結的 snapshot 與 idempotency key，寫入 PostgreSQL／SQLite fallback 的 `analysis_jobs` 後回 `202`。HTTP request 不 import 原引擎、不執行 shell、不接受任意 Python／SQL／路徑，API 會明確回報 `CELERY_NOT_CONNECTED`。

P3 新增 `job_outbox`、Celery allow-listed task、scheduler lease 與 watchdog。RabbitMQ 未啟動時仍回報 `CELERY_NOT_CONNECTED`，但 job 與 outbox 保留於資料庫供 scheduler 重試。

P35 新增 project-scoped `job_dead_letters` quarantine。outbox 投遞達到 bounded attempt、Celery retry exhaustion 或 watchdog heartbeat stale 時，工作會 fail-closed、保留錯誤與通知，且不再無限重試。`reconcile_failed_jobs()` 只修復 durable 狀態與確認一致性，不重新執行研究引擎；`GET /api/v1/operations/dead-letters` 唯讀，reconciliation mutation 只允許 `system_admin`。Prometheus 另外暴露 worker events、open dead-letter 與 outbox backlog aggregate metrics。

## Celery／RabbitMQ 可靠運作方案

P2 接通時，API 仍只做以下交易：

1. 在同一資料庫交易中寫入 `QUEUED` job、snapshot hash、研究方案版本、requester 與參數白名單。
2. 以唯一 `idempotency_key` 發送 Celery task；broker 投遞失敗時 job 保留 `QUEUED` 並由 outbox／reconciler 重試，不直接在 request 補跑。
3. worker claim 後更新 `RUNNING`、`claimed_at`、`heartbeat_at`；使用 `acks_late`、可見性逾時與有限重試。每次重試必須以 job／snapshot／engine version 組成 deterministic output path，不覆寫既有證據。
4. worker 只呼叫 `backend/p1/research_adapter.py` 的 allow-listed entrypoint；資料輸入只能是凍結 snapshot manifest 指向的受控檔案，不能由前端傳入 command string。
5. worker 成功寫入 output manifest、output hashes、method／software version、QC 與 science state，才把 job 設為 `SUCCEEDED`；失敗保留 stderr、失敗分類、attempt 與 `FAILED`，不得偽造空結果。
6. watchdog 只回收 heartbeat 超時的 `RUNNING` job；重啟後可安全重新 claim。明確區分可重試的暫時性 I/O 與不可重試的 contract／science stop。

## 排程器規則

全系統只部署一個 scheduler leader（PostgreSQL advisory lock 或明確 leader lease）；排程器只產生 idempotent job，不直接跑分析。每個排程任務保存 schedule version、最後觸發時間與 next run；重啟採 misfire policy，不因多個 API replica 重複觸發。排程器與 worker 分離，所有計算仍可由人工 PI 核准後才進入研究流程。

## 研究責任界線

背景工作可以執行原有統計／演變／機器學習程式，但不能自行放行 L3、發出正式養殖警示、更新模型門檻或控制投餵／增氧／換水。資料、計算、science review、release 四個狀態軸分開；P1 只實作資料收件與 job durable seam。

