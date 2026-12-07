# P40 研究工作目錄驗收

- 日期：2026-12-07（Asia/Taipei）
- 基線：`main` / `bb644f3ad9e8955b72361ecd7864531757939bea`
- 分支：`codex/p40-research-job-directory`

## 使用者可見功能

研究工作頁新增「研究工作目錄」：

- 顯示目前 project scope 的研究工作數量、已完成、執行中與失敗數量。
- 以 job ID、snapshot ID 或研究類型搜尋。
- 依全部、已完成、執行中、排隊中、失敗篩選。
- 選取工作後，前台同步讀取該工作對應的研究結果、驗證狀態、版本歷程、Plotly 比較、來源追溯、生命週期與發布閘門。
- 沒有工作或篩選無結果時，顯示清楚的空狀態。
- 所有清單資料與研究數值來自既有 API，不在前端產生研究結果。

## 權限與文案

- 六角色均維持同一 project scope 的可查看目錄。
- 目錄只提供查看與選取，不新增跨角色寫入權限。
- 原有資料收件、QC、snapshot freeze、analysis job、PI 審查與系統管理權限維持不變。
- 保留必要科研狀態：`SYNTHETIC_ONLY`、`LOCKED`。
- 目標文案掃描持續排除 AI 式口號、登入引導語與無效防禦聲明。

## 驗收命令

- `npm run build`
- `npm test -- --run`
- 前台目標文案掃描
- GitHub Actions：backend/API 負向測試、OIDC、Keycloak、Chromium、六角色、物種流程與 mobile viewport E2E

本機瀏覽器服務目前未同時啟動，因此工作目錄的實際瀏覽器驗收由 PR CI 乾淨 runner 執行。\n\n## 驗收結果\n\nGitHub Actions PR run #357：PASS。\n\n- backend 與 API 負向測試：PASS\n- frontend unit tests / build：PASS\n- 本機 OIDC 與 Keycloak：PASS\n- 六角色權限與負向 E2E：PASS\n- 研究工作目錄搜尋／狀態篩選：PASS\n- 物種資料流程與 mobile viewport E2E：PASS\n\n結論：P40 已通過使用者可見功能、角色隔離、文案與手機版回歸驗收。\n