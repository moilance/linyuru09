# P15 本機 worker health／scheduler／watchdog 驗收證據

- 驗收日期：2026-12-06（Asia/Taipei）
- `main` 基線：PR #16 squash merge `fa89227356fc6a31e9c2987fd7ef4625c7b92509`
- 執行環境：本機 Docker RabbitMQ 3.13、SQLite local runtime、Celery 5.4；零付費
- 資料狀態：合成資料與虛構研究工作；`SYNTHETIC_ONLY=true`
- 發布狀態：`scientific_release=false`、`prediction_release=false`、`release_state=LOCKED`

## P15 實作

1. `backend.p3_celery.broker_connected()` 以短 timeout 實際探測已設定的 broker；不派送 task、不啟用 eager mode，失敗時 fail-closed 為 `false`。
2. `/api/v1/health` 與 `/api/v1/operations/status` 不再硬編碼 `celery_connected=false`，運維頁會反映實際 broker 可達性。
3. 新增 `run_p15_operations_acceptance.py`，一次驗證 broker health、single-holder scheduler lease、outbox dispatch、watchdog 與 release lock。
4. 新增測試確認 broker probe 成功與連線失敗均不會直接執行研究工作。

## 實際 runtime 結果

執行命令使用 Docker 容器既有 RabbitMQ 使用者設定；密碼只存在該次 process environment，未輸出或提交：

```text
SYNTHETIC_MODE=true AUTH_MODE=synthetic_headers SECRET_PROVIDER=env \
DATABASE_URL=sqlite:///.../storage/local_oidc/p1_platform.sqlite3 \
CELERY_BROKER_URL=amqp://<local-runtime-user>:<local-runtime-password>@127.0.0.1:5672// \
CELERY_RESULT_BACKEND=rpc:// .venv/bin/python run_p15_operations_acceptance.py
```

```json
{
  "status": "PASS",
  "scope": "LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE",
  "broker_connected": true,
  "scheduler": {
    "status": "LEADER_ACTIVE",
    "leader": true,
    "inspected": 13,
    "dispatched": 13,
    "pending": 0,
    "failed_attempts": 0,
    "celery_available": true,
    "queue": "aqua-research"
  },
  "watchdog": {
    "status": "OK",
    "scanned": 6,
    "stale_failed": 0,
    "timeout_seconds": 1
  },
  "release": {
    "origin": "SYNTHETIC_ONLY",
    "scientific_release": false,
    "prediction_release": false,
    "release_state": "LOCKED"
  }
}
```

本機資料庫原先有 13 筆 pending outbox；scheduler 將它們依既有正式 queue 規則重新投遞，沒有直接在 API request 內執行研究，也沒有改變發布狀態。

## 測試結果

```text
PYTHONPATH=. .venv/bin/python -m pytest -q tests_p3 tests_p4 tests_p7
24 passed, 2 warnings in 1.03s
```

完整後端回歸與前端 production build 亦須在 PR CI 重新確認。

## 限制

本次是本機 broker／scheduler／watchdog 驗收，不是正式雲端監控或 on-call 驗收。正式 IdP、Secret Manager、PostgreSQL production role、加密備份與外部告警仍未配置；P15 不解除 P7 release gate。
