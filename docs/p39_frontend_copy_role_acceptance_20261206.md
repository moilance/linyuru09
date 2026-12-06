# P39 前台文案與角色視角回歸驗收

- 驗收日期：2026-12-06（Asia/Taipei）
- 基線：`main` / `38dc8909b5e10325066d7f32a63ce99ac3f75575`
- 修正分支：`codex/p39-frontend-copy-role-regression`

## 驗收範圍

1. 前台文案清查：移除 AI 式口號、登入引導語與沒有操作價值的防禦式聲明。
2. 六角色視角：`viewer`、`importer`、`analyst`、`pi`、`qc_reviewer`、`system_admin`。
3. 角色權限：資料收件、研究工作、運維驗收、通知中心、稽核歷程與不可操作區域。
4. 物種資料流程：白蝦、文蛤、牡蠣等物種資料卡，CSV 收件、snapshot、analysis job、研究結果交接。
5. 手機版：Chromium 與 mobile project 的版面及流程可操作性。
6. 重要科研狀態碼仍保留：`SYNTHETIC_ONLY`、`LOCKED`、`發布狀態：LOCKED`。

## 發現與修正

最新 main 的 CI run #339 首次執行物種流程時，發現資料卡與研究流程卡同時使用「送入資料收件」，Playwright 嚴格選取器解析成兩個元素。這不是權限問題，而是同一頁兩個上下文的操作文字不夠區分。

已將研究流程卡的操作改為「開始收件流程」；資料卡仍保留「送入資料收件」。兩個入口的功能不變，但使用者可明確分辨所在上下文。

## 本機驗收結果

- `npm run build`：PASS
- `npm test -- --run`：PASS（2 test files / 5 tests）
- 目標文案掃描：PASS
- 掃描項目包含：`人工智慧`、`AI生成`、`先驗證身份`、`進入研究資料`、`不代表正式科研結論`、`P7 不提供自動發布`、`研究結果不可發布`、`使用本機 OIDC 登入`
- 前端維持資料由 API 提供；沒有以前端硬編碼研究數值取代 API 結果。
- 研究輸出維持合成資料與不可發布狀態。

## CI 驗收狀態

GitHub Actions PR run #343：PASS（乾淨 runner）。

- backend 與 API 負向測試：PASS
- frontend unit tests / build：PASS
- 本機 OIDC 與 Keycloak：PASS
- 六角色權限與負向 E2E：PASS
- 物種資料流程與 mobile viewport E2E：PASS

驗收結論：P39 前台文案、角色視角、物種入口語意與手機版流程通過回歸驗收。
