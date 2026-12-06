# P16 稽核歷程與資料 lineage 驗收證據

- 驗收日期：2026-12-06（Asia/Taipei）
- 基線：PR #17 squash merge `4f5d9083a0bf796d802943fa701bfe505f79370e`
- 範圍：不可覆寫稽核事件、project scope、system_admin 讀取權限、React 稽核頁面
- 資料狀態：合成資料與虛構事件；`SYNTHETIC_ONLY=true`
- 發布狀態：`scientific_release=false`、`prediction_release=false`、`release_state=LOCKED`

## P16 實作

1. 新增 `audit_events` append-only table、`0007_p16_audit_events` migration、事件雜湊與 project scope。
2. 匯入 preflight／submit、IoT 收件、snapshot 凍結、研究工作／修訂、PI 審查、草稿匯出與通知已讀均在同一交易寫入稽核事件；metadata 不含 raw payload、token 或 secret。
3. 新增唯讀 `GET /api/v1/audit-events`；只有 `system_admin` 具備 `admin` capability，沒有 POST／PUT／DELETE 稽核 API。
4. React 新增「稽核歷程」工作台；六角色 E2E 檢查 system_admin 可見、其他角色 locked，並維持手機版無水平溢位。

## 驗收結果

```text
PYTHONPATH=. .venv/bin/python -m pytest -q tests_p16 tests_p3 tests_p4 tests_p7
26 passed, 2 warnings

PYTHONPATH=. .venv/bin/python -m pytest -q tests tests_p1 tests_p2 tests_p3 tests_p4 tests_p6 tests_p7 tests_p16
47 passed, 2 warnings

frontend: npm run test -- --run
2 test files, 5 tests passed

frontend: npm run build
passed; existing Plotly bundle-size warning only
```

本機 Docker PostgreSQL runtime 探測：**PASS（local-only）**。

```json
{
  "status": "PASS",
  "scope": "LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE",
  "database": "postgresql+psycopg",
  "migration": "0007_p16_audit_events",
  "audit_event": {"action": "IMPORT_PREFLIGHTED", "event_hash_length": 64},
  "authorization": {"system_admin": 200, "viewer": 403, "cross_project_event_count": 0},
  "rls": {"rowsecurity": true, "forcerowsecurity": true},
  "release": {"origin": "SYNTHETIC_ONLY", "scientific_release": false, "prediction_release": false, "release_state": "LOCKED"}
}
```

這是本機 Docker PostgreSQL／合成資料驗收，不是正式雲端部署、正式 IdP、Secret Manager 或正式科研發布驗收。

## 科研與發布界線

P16 只增加治理可追溯性，不改變原始研究引擎、資料契約、研究假說、PI 放行條件或 P7 release gate。稽核事件可證明誰在何時對哪個 project resource 執行操作，不等於資料合法授權、科研結果有效或正式發布資格。
