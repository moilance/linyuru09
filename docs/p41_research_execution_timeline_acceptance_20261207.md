# P41 研究工作詳情與分析執行時間線驗收

日期：2026-12-07  
基線：`main` 合併提交 `d2f5603fc5a0fa9344dc6d28af36a141a64200ee`  
功能分支：`codex/p41-research-execution-timeline`

## 使用者可見功能

- 研究工作頁新增「分析執行時間線」詳情區。
- 直接讀取 `/api/v1/analysis-jobs/{job_id}`，顯示工作類型、snapshot、背景 worker 與輸出可用狀態。
- 直接讀取 `/api/v1/analysis-jobs/{job_id}/lifecycle`，按 API 保存順序顯示工作事件、責任角色、時間與 event hash。
- 事件 metadata 可展開查看；未建立工作時顯示清楚的空狀態。
- 顯示建立時間、claim、heartbeat、事件數與目前耗時，沒有使用前端固定數值。
- 研究輸出仍標示 `SYNTHETIC_ONLY`／`LOCKED`，不改變發布閘門。

## 介面與權限

- 延續六角色的 project scope 與 read capability；時間線為唯讀查詢。
- 研究工作清單選取後，詳情、結果、來源追溯與發布閘門同步切換到同一 job。
- 保留明亮背景、低噪音文案、可展開事件欄位與手機版單欄排版。

## 本機驗證

- `cd frontend && npm run build`：PASS。
- `cd frontend && npm test -- --run`：PASS，2 個 test files、5 個 tests。
- 前台文案掃描：PASS，未命中已移除的 AI 術語、空泛標語與防禦式文案。
- 本機 API／Keycloak／Chromium 未同時啟動，因此瀏覽器 E2E 由 GitHub Actions 的乾淨 runner 執行。

## CI 驗收

PR #45 的 GitHub Actions run #367（run id `47811055541`，head `7a06d55`）：PASS。

- backend/API 負向測試：PASS。
- frontend unit tests 與 production build：PASS。
- ephemeral OIDC fixture、Keycloak、OIDC API：PASS。
- 六角色權限與跨 project 負向測試：PASS。
- 研究工作目錄、研究工作詳情、分析執行時間線、物種流程：PASS。
- Chromium desktop 與 mobile viewport：PASS。

## 研究狀態

本階段只改善研究工作資訊的可讀性與追溯操作，不新增研究假說、不改變科研放行條件，也不將合成輸出視為可發布科研結果。
