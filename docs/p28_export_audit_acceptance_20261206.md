# P28 Observation Export Audit 驗收紀錄

日期：2026-12-06（Asia/Taipei）

## 目的

補足 P27 observation extract 的存取稽核。每次 CSV 匯出會產生不可覆寫的 `OBSERVATION_EXPORT_REQUESTED` audit event 與 `X-Export-ID`，保存 actor、scope、篩選條件、資料列數與 export schema version；不記錄 raw payload、token 或 secret。

## 實作範圍

- CSV 匯出成功前以同一資料庫 transaction 寫入 export audit event。
- 回應提供 `X-Export-ID`，方便稽核歷程與外部工作紀錄對應。
- audit event 仍受 project scope 與 system_admin audit read policy 保護。
- 研究結果維持 `SYNTHETIC_ONLY`／`LOCKED`，匯出只代表資料存取被記錄。

## 驗收結果

- P28 targeted backend：3 passed，2 warnings，0.85s。
- 全量 backend regression：208 passed，26 warnings，79.04s。
- frontend unit：5 passed；production build 成功（Vite 6.4.6）。
- GitHub Actions：建立 PR 後執行。

## 放行判定

只有 export ID、audit event、metadata redaction、project scope 與 regression 均通過時，P28 才視為完成。
