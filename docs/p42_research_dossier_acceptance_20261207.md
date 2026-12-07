# P42 研究結果 dossier 驗收紀錄

日期：2026-12-07（Asia/Taipei）  
階段：P42 使用者產品化／研究輸出下載  
狀態：本機驗收完成，等待此 PR 的 GitHub Actions 完整驗收

## 交付內容

P42 在研究工作結果頁新增一個 API 驅動的「研究結果 dossier」區塊，讓使用者從同一個視圖取得：

- 研究工作、研究類型、snapshot、研究引擎與 worker 識別資訊。
- 研究結果摘要、模型與指標數量、驗證狀態及目前來源。
- 執行事件索引：事件名稱、狀態、角色、時間與事件雜湊前綴。
- snapshot manifest SHA-256、source artifact 數量與 project scope。
- 實際 PDF dossier、JSON dossier 與指標 CSV 下載按鈕；下載仍由既有 API endpoint 產生。

## 研究與發布約束

- dossier 所有值來自目前 API 回傳的 research result、lifecycle 與 provenance，不在 React 內硬編碼研究結果。
- `SYNTHETIC_ONLY`、`LOCKED`、`scientific_release=false`、`prediction_release=false` 的現有狀態保留。
- 下載內容仍是研究草稿／可重現性紀錄，不會繞過 P7 發布閘門。
- 既有角色 scope、project 隔離、PI 審查與匯出 API 不變。

## 本機證據

- `frontend/npm run build`：PASS。
- `frontend/npm test -- --run`：PASS（2 test files／5 tests）。
- 前端文案掃描：PASS，未發現已移除的無意義口號、AI 術語或防禦式聲明。
- `frontend/e2e/research-worker-result.spec.ts` 已加入 dossier 可見性、事件索引、LOCKED/SYNTHETIC_ONLY 標示與 PDF 實際下載驗證；既有 Chromium desktop/mobile project 共同執行。

## GitHub Actions

此文件建立時 CI 尚在執行；完成後將補記 `role-permissions` run ID、commit SHA、結果與時間，作為合併前證據。
