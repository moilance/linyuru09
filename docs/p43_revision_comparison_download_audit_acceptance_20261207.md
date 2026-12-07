# P43 研究版本比較與 dossier 下載稽核驗收紀錄

日期：2026-12-07（Asia/Taipei）  
階段：P43 研究版本追蹤／下載稽核  
狀態：驗收完成

## 交付內容

- 研究結果頁新增「研究版本比較」，可從同一版本鏈選取最多兩個 job，透過既有 `/api/v1/research-runs/compare` 顯示實際指標、模型卡數量與驗證狀態。
- dossier 新增「下載歷程」，顯示 PDF／JSON／CSV 格式、下載角色、帳號、時間與事件雜湊前綴。
- 新增 project-scoped `/api/v1/analysis-jobs/{job_id}/download-history`，只回傳去識別化的匯出稽核欄位，不回傳 raw payload、token 或 secret。
- 下載成功後立即重新讀取該 job 的下載歷程，使用者不需離開研究結果頁即可確認紀錄。
- 研究導覽列新增版本比較錨點；版面延續明亮、低噪音與手機單欄設計。

## 權限與研究狀態

- download-history 只要求目前 project scope 的 `read` capability；跨 project 回傳 404，無 read capability 回傳 403。
- 版本比較只使用 API 保存的 verified research output，不在 React 內產生研究數值。
- `SYNTHETIC_ONLY`、`LOCKED`、`scientific_release=false`、`prediction_release=false` 與 P7 發布閘門維持不變。

## 本機證據

- `.venv/bin/python -m pytest -q tests_p43`：PASS（2 tests）。
- `frontend/npm run build`：PASS。
- `frontend/npm test -- --run`：PASS（2 test files／5 tests）。
- 前端文案掃描：PASS，未命中已移除的空泛口號、AI 術語或防禦式聲明。
- `research-worker-result.spec.ts` 已加入下載稽核與版本比較可見性驗證；既有 Chromium desktop/mobile project 共同執行。

## GitHub Actions

PR #47 的 `role-permissions` run #383（run id `47846794432`，head `84df1f7be7eb433c1f57a9b9af099962dbd83126`）：PASS。

- backend/API 回歸與 `tests_p43`：PASS。
- frontend unit tests 與 production build：PASS。
- ephemeral OIDC fixture、Keycloak、OIDC API：PASS。
- 六角色權限與跨 project 負向測試：PASS。
- 研究結果、dossier 下載、版本比較與物種流程：PASS。
- Chromium desktop 與 mobile viewport：PASS。
