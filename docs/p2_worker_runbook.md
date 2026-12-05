# P2 worker runbook

## 目的

P2 worker 只處理已凍結、可追溯的合成研究工作。HTTP API 負責建立 durable job；worker 負責執行原始科研工作包、驗證輸出並回寫狀態。

## 狀態流

`QUEUED → RUNNING → SUCCEEDED` 或 `FAILED`

每次執行都會記錄 `claimed_at`、`heartbeat_at`、錯誤訊息與 `result_json`。worker 不覆寫相同 job 的既有輸出目錄。

## 啟動

```sh
source .venv/bin/activate
SYNTHETIC_MODE=true python run_p2_worker.py --job-id <JOB_ID>
```

不指定 `--job-id` 時，worker 會依建立時間取一筆最早的 `QUEUED` job。P2 目前只接受 `parameters.engine_mode` 為 `demo` 或 `synthetic_demo`；其他值會被標記 `FAILED`，不會轉成 shell 或 Python 命令。

## 輸出與檢查

worker 執行兩個 allow-listed entrypoint：

1. `integrated.py demo --out <controlled-output-dir>`
2. `verify_outputs.py <controlled-output-dir>/results`

只有在 report 與 verifier 同時通過，且來源與 release flags 符合合成限制時，job 才會 `SUCCEEDED`。失敗時保留 stderr 摘要與失敗狀態，不產生假結果。

## 後續接 Celery／排程器的要求

- API、broker、worker 使用同一個 job idempotency contract。
- Celery 使用 late acknowledgement、heartbeat、有限重試與 visibility timeout。
- 重試必須使用 job／snapshot／engine version 形成 deterministic path，不覆寫證據。
- scheduler 以 PostgreSQL advisory lock 或 leader lease 保證單一 leader，只產生 idempotent job，不直接執行研究。
- watchdog 只回收 heartbeat timeout 的 `RUNNING` job，並區分可重試的 I/O 與不可重試的研究契約／science stop。
- 正式環境必須把研究輸出存放在受控 artifact store，並保存 hash、software version、method version 與資料 snapshot manifest。
