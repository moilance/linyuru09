# main 合併後安全驗證紀錄

- 日期：2026-12-05（Asia/Taipei）
- Repository：`moilance/linyuru09`
- main merge commit：`88eca0f239389045eeb1dc01e096035e52a3fa4b`
- PR：`#1 security: generate local test credentials at runtime`
- 合併分支：`codex/public-credential-fixture-cleanup` 已刪除

## 遠端 main 驗證

- GitHub Actions run `47508803494`（Role permission acceptance）：`success`
- `role-permissions` job：`success`
- backend/API negative tests：`success`
- frontend unit tests and build：`success`
- ephemeral OIDC fixtures：`success`
- Keycloak 啟動：`success`
- OIDC API 啟動：`success`
- browser role and negative-permission E2E：`success`
- local services cleanup：`success`

## 本機可重現驗證

- `tests` + `tests_p4`：13 passed；2 warnings
- `vendor/research_engine/test_integrated.py`：35 passed；14 warnings
- frontend unit tests：5 passed
- frontend production build：passed
- 本機 Playwright 角色 E2E：12 passed（6 角色 × Chrome 桌面／iPhone 13 模擬）
- 手機版驗收：6/6 角色登入後無水平溢位，responsive rail 可見
- `.gitignore` 包含 runtime OIDC realm 與 local fixture 路徑
- 遠端 main 的 cleanup evidence 確認固定本機測試密碼、HS256／broker／資料庫／Keycloak 預設值已移除，runtime fixture 改用環境變數或 CSPRNG 產生

## 限制與未完成項目

- 目前工作目錄不是 GitHub clone：本地 `main` 沒有 commit 或 remote，因此本機測試不能宣稱是本地 checkout 的 main；遠端 main 已由上述 post-merge CI 驗證。
- 公開 Git 歷史仍保留舊的合成測試值；本次沒有改寫歷史，也沒有發現它們是正式生產憑證。

## npm 依賴安全驗證

- 完整 `npm --prefix frontend audit --json`：0 個 info、low、moderate、high、critical vulnerability。
- `npm audit --omit=dev`：0 個 production vulnerability。
- 本次不需升級或移除依賴；audit 結果已在可連線 npm registry 的環境完成。

## 前端明亮視覺改版

- `frontend/src/styles.scss`：由深色 console 改為暖白科研工作台，使用青綠主色、清楚狀態色、紙張面板、等邊距網格與 responsive layout。
- 登入頁改為明亮 OIDC／PKCE 驗證卡，保留 `SYNTHETIC_ONLY` 與 scientific release locked 標示。
- Plotly 圖表的背景、格線、軸標籤與 legend 改為明亮高對比配色。
- `frontend/index.html` 補上明亮 theme-color 與頁面 meta description。
- 登入頁、總覽與研究輸出頁移除口號式大標，改用「登入研究平台」、「資料收件與品質狀態」、「研究輸出狀態」等資訊型標題。
- 已以 `rg` 掃描前端與驗收文件，未發現舊版口號式標題或宣傳文案。
- 瀏覽器預覽已確認登入頁可正常渲染；前端 unit 5 passed、production build passed；Plotly 的 inline font 亦調整為亮色背景可讀的深青綠。

## 結論

main 合併後的正式 GitHub CI、應用程式安全回歸驗收、六角色雙 viewport E2E 與 npm dependency audit 通過。科研結果仍維持合成資料與不可發布鎖定；公開歷史清理與正式部署前的雲端安全驗收仍是後續工作。
