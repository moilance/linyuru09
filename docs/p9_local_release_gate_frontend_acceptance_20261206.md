# P9 本機科研驗收可見性與 React 閘門面板

- 日期：2026-12-06（Asia/Taipei）
- 範圍：React 前台顯示 P7 release gate、合成結果鎖定、桌面／手機角色 E2E
- 狀態：**LOCAL_ONLY / SYNTHETIC_ONLY / RELEASE LOCKED**

## 本階段變更

- 研究工作頁新增唯讀「研究結果發布閘門」面板。
- 面板使用 `GET /api/v1/analysis-jobs/{job_id}/release-gate` 的實際回傳，不在前端計算或硬編碼通過條件。
- 顯示每項 check 的 `PASS`／`BLOCKED`、actual、required、阻擋理由、評估工作與評估時間。
- `can_publish` 永遠顯示不可發布；前台沒有發布 mutation、解鎖按鈕或科研結果放行操作。
- 手機版將 gate summary 改為兩欄、check list 改為單欄，沿用既有明亮視覺與鍵盤 focus style。

## 實測結果

- React/Vitest：`5 passed`。
- TypeScript／Vite production build：通過；既有 chunk size warning 仍存在，未新增 runtime error。
- Playwright：`12 passed`，包含 Chrome 桌面與 iPhone 13；viewer、importer、analyst、pi、qc_reviewer、system_admin 六角色的權限與手機版無水平溢位驗收均通過。
- 既有 P7 API 實機證據：合成 job gate 回傳 `BLOCKED`、`can_publish=false`、`release_state=LOCKED`；PI `APPROVE` 不會單獨解鎖。

## 邊界

- 本階段只改善科研狀態與驗收可見性，不改研究假說、研究引擎、資料契約、PI 放行條件或正式部署安全條件。
- 本機 Keycloak、local secret fixture、PostgreSQL/RabbitMQ 仍屬免費 local-only 驗收；不宣稱正式雲端 OIDC、AWS Secret Manager 或正式資料發布。
