# P17 稽核完整性與 append-only runtime 驗收證據

- 驗收日期：2026-12-06（Asia/Taipei）
- `main` 基線：PR #18 squash merge `59d355dd466b0a1a8f94076cf773bab4adfdeb7f`
- 範圍：audit event 雜湊重算、完整性 API、PostgreSQL 禁止 UPDATE／DELETE trigger、前台狀態呈現
- 資料狀態：合成資料與虛構事件；`SYNTHETIC_ONLY=true`
- 發布狀態：`scientific_release=false`、`prediction_release=false`、`release_state=LOCKED`

## P17 實作

1. `compute_audit_event_hash()` 統一產生事件雜湊；`GET /api/v1/audit-events/integrity` 逐筆重算，任何異常回傳 `BLOCKED`。
2. Alembic `0008_p17_audit_append_only` 在 PostgreSQL 建立 trigger，UPDATE／DELETE 直接拒絕；寫入權限仍僅保留 INSERT。
3. React 稽核頁顯示完整性 PASS／BLOCKED 與已檢查事件數，不將 PASS 解讀為科研發布資格。

## 驗收結果

```text
PYTHONPATH=. .venv/bin/python -m pytest -q tests_p17 tests_p16 tests_p3 tests_p4 tests_p7
27 passed, 2 warnings

frontend: npm run test -- --run
2 test files, 5 tests passed

frontend: npm run build
passed; existing Plotly bundle-size warning only

本機 PostgreSQL runtime：migration 0008、完整性 API、append-only trigger：PASS
```

```json
{
  "status": "PASS",
  "scope": "LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE",
  "database": "postgresql+psycopg",
  "integrity": {"status": "PASS", "checked_events": 2, "invalid_event_ids": []},
  "append_only_trigger": "PASS",
  "release": {"origin": "SYNTHETIC_ONLY", "scientific_release": false, "prediction_release": false, "release_state": "LOCKED"}
}
```

P17 只強化治理資料的可偵測篡改與資料庫不可覆寫性，不改變原始研究引擎、科研假說、資料契約、PI 放行條件或 P7 release gate。
