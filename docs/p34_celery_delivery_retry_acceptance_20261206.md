# P34 Celery delivery、retry、atomic claim 與 outbox idempotency 驗收

- 日期：2026-12-06（Asia/Taipei）
- 階段：P34
- 研究資料狀態：`SYNTHETIC_ONLY`
- 科研結果發布：`LOCKED`
- 目的：驗證背景工作在重複投遞、暫時性失敗、worker retry、並行 claim 與重複 outbox enqueue／dispatch 下，不會重複執行、遺失工作或越過研究發布閘門。

## 本階段實作

1. `backend/p2_worker.py`
   - 以條件式 `UPDATE ... WHERE status = QUEUED` 實作原子 claim。
   - claim 失敗時不建立第二筆 attempt；同一 `job_id` 的重複投遞會回傳 `DUPLICATE_DELIVERY_IGNORED` 並留下稽核事件。
   - `WorkerRetryableError` 與 subprocess timeout 會保留工作為 `QUEUED`、結束本次 attempt 為 `RETRY`，並記錄 retry audit。
2. `backend/p3_celery.py`
   - Celery task 使用 late acknowledgement、worker lost reject 與 bounded retry。
   - retry 次數由工作參數控制，預設 3 次、上限 5 次；延遲採指數退避並封頂 300 秒。
   - retry 耗盡後才標記 `FAILED`、結束 attempt、產生通知及 `ANALYSIS_JOB_RETRY_EXHAUSTED` 稽核事件。
3. `backend/p3_dispatch.py`
   - `enqueue_job` 對相同 `job_id` 重複呼叫回傳既有 outbox。
   - dispatch 使用 `PENDING`／`DISPATCHING` 原子 claim；broker 發送成功只允許一次狀態轉移為 `DISPATCHED`。
   - 中斷留下的 `DISPATCHING` 項目可在 recovery window 後重新處理，失敗採 backoff。
4. `.github/workflows/role-permission-acceptance.yml`
   - 將 `tests_p34` 納入乾淨 runner 的後端回歸驗收。

## 驗收證據

| 範圍 | 指令／結果 | 判定 |
|---|---|---|
| P34 targeted | `PYTHONPATH=. ./.venv/bin/pytest -q tests_p34` → `4 passed` | PASS |
| 全後端回歸 | `PYTHONPATH=. ./.venv/bin/pytest -q` → `222 passed, 26 warnings` | PASS |
| React 前端 | `npm run test -- --run` → `2 files / 5 tests passed` | PASS |
| React production build | `npm run build` → Vite build success | PASS |

## 研究與安全邊界

- 測試使用合成資料與虛構工作，不代表真實養殖研究結果。
- `scientific_release=false`、`prediction_release=false`、`release_state=LOCKED` 維持不變。
- 本文件未宣稱 PostgreSQL／RabbitMQ／正式 IdP 的 production runtime 已完成；本階段驗收的是可重現的 worker、Celery 邊界與 outbox 狀態機測試。
