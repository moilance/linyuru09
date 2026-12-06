# P14 本機 Celery／RabbitMQ 分散式研究工作驗收證據

- 驗收日期：2026-12-06（Asia/Taipei）
- `main` 基線：PR #15 squash merge `50b014f840421761b4d93227ae71d12a6fa9957b`
- 執行環境：本機 Docker RabbitMQ 3.13、SQLite local runtime、Celery 5.4、原始 P2 research engine；零付費
- 資料狀態：合成資料與虛構研究工作；`SYNTHETIC_ONLY=true`
- 發布狀態：`scientific_release=false`、`prediction_release=false`、`release_state=LOCKED`

## P14 實作

1. `dispatch_pending_once` 新增 `job_id` 定向選擇與 `queue` 參數；預設仍使用正式 `aqua-research` queue，既有 API／scheduler 行為不變。
2. `dispatch_task` 支援明確 queue，維持 Celery late acknowledgement、JSON serializer 與 allow-listed task。
3. 新增 `run_p14_celery_acceptance.py`：建立一筆合成 durable job，啟動隔離的 `p14-aqua-research` Celery worker，完成 broker handshake、定向 outbox dispatch，等待 worker 寫回結果並檢查 attempt／notification／release lock。
4. 隔離 queue 只用於本機驗收，避免既有本機 worker 與驗收 worker 競爭同一筆工作；正式 queue 預設沒有改名。

## 實際 runtime 結果

執行命令使用 Docker 容器既有 RabbitMQ 使用者設定；密碼只透過該次 shell process environment 傳遞，未輸出、未寫入 repository：

```text
SYNTHETIC_MODE=true AUTH_MODE=synthetic_headers SECRET_PROVIDER=env \
DATABASE_URL=sqlite:///.../storage/local_oidc/p1_platform.sqlite3 \
CELERY_BROKER_URL=amqp://<local-runtime-user>:<local-runtime-password>@127.0.0.1:5672// \
CELERY_RESULT_BACKEND=rpc:// .venv/bin/python run_p14_celery_acceptance.py
```

```json
{
  "status": "PASS",
  "scope": "LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE",
  "job_id": "job_23d421629db8412c97c7da20346b8107",
  "celery_handshake": {"p14@local-host": {"ok": "pong"}},
  "dispatch": {
    "inspected": 1,
    "dispatched": 1,
    "pending": 0,
    "failed_attempts": 0,
    "celery_available": true,
    "queue": "p14-aqua-research"
  },
  "job_status": "SUCCEEDED",
  "outbox_status": "DISPATCHED",
  "attempt": {"status": "SUCCEEDED", "worker_id": "celery:outbox_<task-id>"},
  "notification": "JOB_DRAFT_READY",
  "release": {
    "origin": "SYNTHETIC_ONLY",
    "scientific_release": false,
    "prediction_release": false,
    "release_state": "LOCKED"
  }
}
```

## 測試結果

```text
PYTHONPATH=. .venv/bin/python -m pytest -q tests_p3 tests_p2 tests_p7
15 passed, 2 warnings in 22.77s
```

新增測試確認指定 `job_id` 只 dispatch 目標 outbox，另一筆 pending job 保持 `PENDING`；queue 名稱與 task id 均由驗收結果核對。

## 限制

這是本機 RabbitMQ／Celery 分散式執行驗收，不是正式雲端部署驗收。正式 PostgreSQL、正式 IdP、Secret Manager、加密備份與外部監控告警仍需另行提供服務設定後驗收。P14 沒有新增發布 mutation，也沒有解除 P7 release gate。
