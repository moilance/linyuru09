# P10 React／API／Plotly／P7 瀏覽器回歸驗收（2026-12-06）

## 範圍

本次為零付費、本機回歸驗收。React 前台透過 Vite 連接本機 FastAPI；FastAPI 使用本機 OIDC、PostgreSQL 與 RabbitMQ 設定。資料與研究輸出維持 `SYNTHETIC_ONLY`，不可作為正式科研結論、風險警示或管理建議發布。

## 本機服務

- React/Vite：`http://127.0.0.1:5173`
- FastAPI：`http://127.0.0.1:8000`
- Keycloak local OIDC：`http://127.0.0.1:8080/realms/aqua-local`
- API runtime health：`auth_mode=oidc`、`database_mode=postgresql`、`synthetic_mode=true`、`scientific_release_locked=true`
- 未帶 OIDC Bearer token 的 API health request 回 `401`，符合 OIDC 保護路徑。

## API／研究結果證據

以本機 PI fixture 取得短期 OIDC token，唯讀查詢 API：

```text
research job: job_f47f8f00f7ed419785e1bfb3b8090e55
status: SUCCEEDED
origin: SYNTHETIC_ONLY
model_cards: 18
metrics: 54
figure traces: 1
source: verified research output / metrics.csv
scientific_release: false
prediction_release: false
```

P7 release-gate API：

```text
status: BLOCKED
can_publish: false
release_state: LOCKED
blocking_codes: DATA_ORIGIN, PI_REVIEW, PRODUCTION_MODE, SECRET_MANAGER,
                OIDC_ENDPOINTS, METRICS_AUTH, ENCRYPTED_BACKUP
release mutation: disabled_in_p7
```

## React 瀏覽器檢查

使用本機 OIDC Authorization Code + PKCE 登入 `pi`，進入「研究工作」頁：

- 頁面顯示研究工作 `SUCCEEDED`、驗證狀態 `ok`、checked files `24`。
- P7 面板直接顯示 API 回傳的 `BLOCKED`、`NO · P7 LOCK`、`release state: LOCKED` 與阻擋理由。
- Plotly 實際渲染：`.research-chart-panel .js-plotly-plot` = `1`、`svg` = `13`。
- 圖表標示 `verified research output / metrics.csv`、`Brier score from metrics.csv` 與 `54 verified metric rows`。
- 研究工作頁發布按鈕數量 = `0`；前台沒有自動發布或解鎖控制。

## 角色／手機回歸

```text
frontend npm run test:e2e（Chrome channel，桌面 + iPhone 13）：12 passed
```

六角色 `viewer`、`importer`、`analyst`、`pi`、`qc_reviewer`、`system_admin` 的權限顯示、運維狀態、通知中心與手機版無水平溢位均通過。

CI 模式額外嘗試使用 Playwright bundled Chromium；該 runner 本機尚未下載 `chromium_headless_shell`，因此 6 個 desktop Chromium case 是瀏覽器執行檔缺件，不是平台斷言失敗；同次 mobile Chrome 6/6 通過。已以已安裝的 Chrome channel 完成全套 12/12 回歸。

## 結論與限制

本次 React／API／Plotly／P7 瀏覽器回歸：**PASS（本機測試範圍）**。

本次不宣稱正式雲端 OIDC、AWS Secret Manager、正式資料集、正式科研模型發布、正式風險預測或正式部署資格。研究結果仍為 `SYNTHETIC_ONLY`，`scientific_release=false`、`prediction_release=false`、`release_state=LOCKED`。
--- secret scan ---
13:- 未帶 OIDC Bearer token 的 API health request 回 `401`，符合 OIDC 保護路徑。
17:以本機 PI fixture 取得短期 OIDC token，唯讀查詢 API：
