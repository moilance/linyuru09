# P36 使用者產品化與前後台分區驗收

日期：2026-12-06（Asia/Taipei）  
階段：P36 產品化第一輪  
環境：零付費本機、React + TypeScript + SCSS、FastAPI、Keycloak local OIDC、SQLite local test fallback  
資料狀態：`SYNTHETIC_ONLY`  
發布狀態：`LOCKED`；`scientific_release=false`、`prediction_release=false`

## 本階段完成

P36 先處理使用者看得到的產品結構，暫停增加不可見的背景基礎能力。

1. React 前台改成兩個明確工作空間：
   - **研究工作台**：總覽、資料收件、品質管理、時間序列、研究工作、通知中心。
   - **平台管理**：運維驗收、失敗任務、稽核歷程；管理功能仍依角色鎖定。
2. 一般使用者首頁改為可理解的三步工作流程：**收進資料 → 檢查品質 → 執行研究**。
3. 首頁提供可直接操作的人工 CSV／Excel preflight、IoT 測試事件、QC PASS 時間序列、最近批次與資料範圍。
4. `system_admin` 可在獨立的「失敗任務」頁查看 P35 `/api/v1/operations/dead-letters` 回傳的隔離任務，並呼叫 `/api/v1/operations/reconcile`；其他角色只能查看已授權的管理頁，不能執行 reconciliation。
5. 主流程移除 P0/P1/P2 等內部階段名稱與無意義標語；工程細節留在研究、運維與稽核頁的上下文中。
6. 保留既有 API、角色能力、資料契約、研究引擎與發布閘門，不在前端硬編碼科研結果。

## 實際瀏覽器證據

本機 API 重啟後，使用 `local-system-admin` 登入並由 React 實際讀取 API：

| 項目 | 瀏覽器看到的 API 回應 |
| --- | --- |
| 目前 project | `SYNTHETIC-PROJECT` |
| 觀測資料 | 76 筆 |
| QC 合格觀測 | 76 筆 |
| 資料批次 | 20 批 |
| Plotly 合格點 | 38 points |
| 失敗任務 | 0 open |
| 研究狀態 | 已有研究草稿；不可發布 |

研究工作台首頁可見三步流程、資料摘要、Plotly 圖表、快速收件與最近批次。平台管理的「失敗任務」頁可見待處理數、重新整理、reconciliation 控制與 `release state: LOCKED`。

## 測試結果

| 檢查 | 指令／結果 | 狀態 |
| --- | --- | --- |
| 前端單元測試 | `npm test -- --run`：2 files、5 tests passed | PASS |
| TypeScript／production build | `npm run build`：`tsc -b` 與 Vite build 完成 | PASS |
| 既有 Chrome／手機版回歸 | `npm run test:e2e`：18 passed | PASS |
| P36 產品空間 Chrome／手機版 | `npx playwright test e2e/product-workspaces.spec.ts`：2 passed | PASS |
| 前端 bundle 警告 | Plotly vendor bundle 約 5 MB，Vite 顯示 chunk > 500 kB | WARN；不阻擋本階段，後續可做 code-splitting |

## P36 尚未宣稱完成

- 尚未宣稱正式雲端部署、正式 IdP、AWS Secret Manager 或 PostgreSQL／RabbitMQ production runtime。
- 尚未把合成資料升格為真實科研結果；研究輸出仍不可發布。
- 尚未把所有研究頁拆成獨立部署的前後端服務；本階段完成的是同一 React 應用內可見的使用者工作台與管理工作台分區。
- 大型運算、Celery、scheduler、watchdog、outbox、dead-letter 的既有後端能力未被前端重新實作，只接上可讀的管理視圖與既有管理 API。

## 主要變更

- `frontend/src/App.tsx`
  - 新增研究工作台首頁、平台管理導覽、失敗任務頁、角色中文名稱與 P35 API 型別／資料接線。
  - 維持六種角色的既有能力矩陣與禁寫行為。
- `frontend/src/styles.scss`
  - 新增明亮的工作台／管理台視覺層級、流程卡、資料摘要、失敗任務隔離區與手機版排版。
- `frontend/e2e/product-workspaces.spec.ts`
  - 驗證研究工作台與平台管理分區、不可發布狀態、失敗任務頁與 reconciliation 控制。

