# P32 manifest integrity gate acceptance

日期：2026-12-06（Asia/Taipei）  
階段：P32 研究工作建立前的 snapshot manifest 完整性強制閘門  
資料狀態：`SYNTHETIC_ONLY`；`scientific_release=false`；`prediction_release=false`；`release_state=LOCKED`

## 本階段完成內容

- 抽出共用 `_verify_snapshot_manifest`，研究建立 API 與 manifest verification API 使用同一份伺服器端檢查。
- 新研究工作只有在 manifest verification `PASS` 時才建立；檢查不通過回傳 HTTP 409，且不寫入 `AnalysisJob`。
- PASS 寫入 `SNAPSHOT_MANIFEST_VERIFIED_FOR_ANALYSIS` 稽核事件，再寫入 `ANALYSIS_JOB_CREATED`。
- BLOCKED 寫入 `ANALYSIS_JOB_BLOCKED_MANIFEST_INTEGRITY`，包含 blocking codes、manifest hash 與重算 hash。
- 缺失來源 artifact／import reference 也視為完整性阻擋；跨 project snapshot 維持 HTTP 404，不洩漏資源存在與否。
- CI backend job 已納入 P16–P30 與 P32 測試資料夾，避免 P32 只在本機執行。

## 驗收證據

| 檢查 | 結果 |
|---|---:|
| `./.venv/bin/pytest -q tests_p32 tests_p30` | **5 passed** |
| `./.venv/bin/pytest -q` | **216 passed, 26 warnings**（82.59 秒） |
| 研究建立前 PASS 路徑 | 202 Accepted；job 建立；PASS 與建立事件均存在 |
| 竄改 manifest 路徑 | 409；`MANIFEST_HASH` 阻擋；沒有 job；BLOCKED 稽核事件存在 |
| 跨 project 路徑 | 404；不執行 manifest gate、不洩漏 snapshot |

## 未宣稱事項

本證據只證明本機測試與合成資料閘門行為，不代表正式 PostgreSQL／RabbitMQ／雲端 IdP 或正式科研資料已驗收。研究結果仍不可直接發布。
