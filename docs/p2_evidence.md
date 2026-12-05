# P2 合成研究引擎背景整合證據

本階段把原科研工作包接到獨立背景程序，但只開放 `SYNTHETIC_MODE=true` 與 `engine_mode=demo`。這是工程整合驗證，不是科研結論，也不會將結果標記為可發布模型或正式養殖警示。

## 已完成的邊界

- `backend/p2_worker.py` 以獨立 process claim 一筆 `QUEUED` `analysis_job`。
- worker 只經由 `backend/p1/research_adapter.py` 的 allow-list 呼叫保留的 `integrated.py demo`。
- 研究引擎完成後，worker 會要求 `results/report.json`，再呼叫 `verify_outputs.py`。
- `origin` 必須是 `SYNTHETIC_ONLY`，且 `scientific_release=false`、`prediction_release=false`；任一條件不符即 `FAILED`。
- 研究輸出按 `storage/p2_runs/{job_id}` 分隔，既有目錄不覆寫。
- API 不在 HTTP request 執行研究運算；結果可由 `GET /api/v1/analysis-jobs/{job_id}` 查詢。

## 重現測試

```sh
PYTHONDONTWRITEBYTECODE=1 ./.venv/bin/python -m pytest -q tests_p2
```

2026-12-05 實際結果：

```text
3 passed, 2 warnings in 23.12s
```

與 P1 及既有相容性測試合併回歸：

```text
PYTHONDONTWRITEBYTECODE=1 ./.venv/bin/python -m pytest -q tests tests_p1 tests_p2
13 passed, 2 warnings in 23.86s
```

保留的原科研工作包獨立 verifier 也再次通過：24 個輸出檔、3,351 筆 prediction rows、最大機率重建誤差 `2.525757381022231e-15`、SQLite integrity `ok`。

以 `vendor/research_engine_original.zip` 解壓內容與目前 `vendor/research_engine/` 做 `diff -qr`，差異行數為 `0`；原研究引擎未被 P2 接入修改。

測試實際跑過原引擎與驗證器，確認：

- `results/report.json` 已產生。
- `database_integrity` 為 `ok`。
- `max_absolute_probability_reconstruction_error < 1e-10`。
- API 回傳 `research_result_available=true`，但 `scientific_release=false`。
- `engine_mode=python -c` 被拒絕，沒有建立輸出目錄，也沒有執行任意命令。

## 手動執行方式

先由凍結 snapshot 建立 analysis job，參數必須是合成驗證模式：

```json
{
  "snapshot_id": "<FROZEN_SNAPSHOT_ID>",
  "job_type": "biostatistics",
  "idempotency_key": "p2-demo-<unique-key>",
  "parameters": {"engine_mode": "demo"}
}
```

API 回傳 job id 後，在另一個獨立程序執行：

```sh
SYNTHETIC_MODE=true ./.venv/bin/python run_p2_worker.py --job-id <JOB_ID>
```

結果輸出於 `storage/p2_runs/<JOB_ID>/results/`，狀態可用：

```sh
curl -H 'X-User-ID: analyst-1' \
     -H 'X-Role: system_admin' \
     -H 'X-Project-ID: SYNTHETIC-PROJECT' \
     http://127.0.0.1:8000/api/v1/analysis-jobs/<JOB_ID>
```

## 尚未宣稱完成

本階段尚未接上 Celery/RabbitMQ、正式 scheduler leader、PostgreSQL 實機、OIDC/RLS、真實養殖資料或 PI 科研放行。`P2_LOCAL_WORKER` 是可驗證的本機背景程序接縫，不能當成正式生產佈署。
