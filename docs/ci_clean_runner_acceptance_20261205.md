# CI clean-runner 等價驗收紀錄

- 驗收日期：2026-12-05（Asia/Taipei）
- 驗收性質：本機 Docker clean-runner parity；不是 GitHub-hosted Actions run
- Git 狀態：初次本機 parity 驗收時尚未連接 remote；後續已完成 GitHub 授權、commit 與 Actions 實際 run
- 對應 workflow：[role-permission-acceptance.yml](../.github/workflows/role-permission-acceptance.yml)
- GitHub workflow 已加入 `workflow_dispatch`，目前可由 repository 的 Actions 頁面手動觸發

## Clean runner

- Runner image：`node:22-bookworm`
- Architecture：Docker Desktop Linux/arm64
- Python：容器內全新 Python 3.11 virtualenv
- Frontend dependency：全新 `npm ci`
- Browser：全新 `npx playwright install --with-deps chromium`
- Keycloak：全新 `quay.io/keycloak/keycloak:26.0.7`，獨立 Docker network，載入本機測試 realm
- API：同一 clean runner 內以 uvicorn 啟動，OIDC 指向隔離 Keycloak；資料庫使用暫存 SQLite fixture
- 研究資料：僅 `SYNTHETIC_ONLY`；科研與預測 release lock 維持關閉

## 結果

| 驗收項目 | 結果 |
|---|---:|
| Backend pytest：`tests tests_p1 tests_p2 tests_p3 tests_p4` | **27 passed** |
| Frontend Vitest | **5 passed** |
| TypeScript + Vite production build | **passed** |
| Keycloak OIDC discovery | **HTTP 200** |
| FastAPI `/docs` startup probe | **passed** |
| Playwright Chromium role／negative-permission E2E | **6 passed** |

Playwright 覆蓋 `viewer`、`importer`、`analyst`、`pi`、`qc_reviewer`、`system_admin` 六種角色，並實際通過本機 OIDC Authorization Code + PKCE 登入、角色能力顯示、收件控制與登出流程。

## 驗收期間修正

clean runner 首次執行暴露出 P4 依賴清單不完整；已在 `requirements-p4.txt` 補入原研究引擎與測試實際需要的 `scikit-learn`、`xlrd`、`jinja2`、`scipy`、`statsmodels`、`matplotlib`、`psutil`、`threadpoolctl`，修正後完整重跑通過。

前端 build 有 Plotly bundle size warning；`npm ci` 回報 8 個 audit vulnerabilities（3 moderate、3 high、2 critical），本次不影響功能驗收，但列為正式部署前的依賴安全修補事項。

## 邊界與下一步

本節記錄的是初次本機 Docker parity 驗收，當時尚不等同 GitHub hosted runner；後續的實際 GitHub Actions 結果記錄於下節。

## GitHub Actions 實際 run

本次 repository 授權完成後，已將平台推送至 `moilance/linyuru09` 的 `main`，並由 push 自動觸發正式 GitHub-hosted runner：

- commit：`2209aae46e3973491164ee0f9d905dcca3b3dcfe`
- workflow：`Role permission acceptance`
- run：`47499388412`
- conclusion：**success**
- job：`role-permissions` **success**
- 後端測試、前端 unit/build、Playwright Chromium、Keycloak discovery、OIDC API startup、六角色 E2E 與服務清理均成功
- run URL：<https://github.com/moilance/linyuru09/actions/runs/47499388412>

因此，本專案現在同時具備本機 Docker clean-runner parity 證據與一次實際 GitHub Actions 成功驗收；科研結果仍維持 `SYNTHETIC_ONLY`、不可發布。
