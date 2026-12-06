# P18 研究工作生命週期稽核驗收證據

- 驗收日期：2026-12-06（Asia/Taipei）
- `main` 基線：PR #19 squash merge `99cffabb98c82efe310ebac1895f08e9cff293d1`
- 範圍：scheduler dispatch、worker RUNNING／SUCCEEDED／FAILED、watchdog stale failure 的 audit lineage
- 資料狀態：合成資料與虛構研究工作；`SYNTHETIC_ONLY=true`
- 發布狀態：`scientific_release=false`、`prediction_release=false`、`release_state=LOCKED`

## P18 實作

1. outbox dispatch 成功／失敗寫入 `ANALYSIS_JOB_DISPATCHED`／`ANALYSIS_JOB_DISPATCH_FAILED`。
2. worker claim、成功、失敗寫入 `ANALYSIS_JOB_RUNNING`、`ANALYSIS_JOB_SUCCEEDED`、`ANALYSIS_JOB_FAILED`。
3. watchdog fail-closed 寫入 `ANALYSIS_JOB_WATCHDOG_FAILED`，保留 timeout 與原始錯誤理由。
4. 事件仍使用 P17 hash integrity 與 PostgreSQL append-only trigger；不增加任何發布或管理建議能力。

## 驗收結果

```text
PYTHONPATH=. .venv/bin/python -m pytest -q tests_p18 tests_p17 tests_p16 tests_p3 tests_p4 tests_p7
4 passed in 24.12s

PYTHONPATH=. .venv/bin/python -m pytest -q tests tests_p1 tests_p2 tests_p3 tests_p4 tests_p6 tests_p7 tests_p16 tests_p17 tests_p18
52 passed, 2 warnings in 74.62s

本機 P18 lifecycle acceptance：PASS
- worker success：ANALYSIS_JOB_RUNNING -> ANALYSIS_JOB_SUCCEEDED
- worker failure：ANALYSIS_JOB_RUNNING -> ANALYSIS_JOB_FAILED
- scheduler dispatch success：ANALYSIS_JOB_DISPATCHED
- scheduler dispatch failure：ANALYSIS_JOB_DISPATCH_FAILED
- watchdog stale：ANALYSIS_JOB_WATCHDOG_FAILED，stale_failed=1
- scope：LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE
```

研究計算結果仍由原始 allow-listed engine 產生；P18 只補足工作程序狀態的可追溯性，不能把工作成功或 audit PASS 解讀為科研結果有效或正式發布資格。

P18 已於 PR #20 合併至 `main`；P19 將把相同的 job-scoped lifecycle audit 以唯讀 API 與 React 研究頁時間線呈現。
