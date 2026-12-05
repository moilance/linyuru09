# P4 本機 OIDC 測試 Runbook

本文件只描述免費、本機、不可發布的驗收。它不建立 AWS 資源，不代表正式 IdP、AWS Secrets Manager、雲端備份或正式部署通過。

## 1. 啟動本機 IdP

Keycloak 只使用本機 Docker volume；realm 匯入檔 `local-oidc/aqua-local-realm.json` 由公開的 template 與執行時環境變數產生。管理帳密與測試使用者密碼都只存在於本機／CI 的執行時 fixture，不得帶到正式環境。

```sh
export KC_BOOTSTRAP_ADMIN_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
export AQUA_E2E_TEST_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
./.venv/bin/python scripts/generate_local_oidc_fixtures.py
DOCKER=/Applications/Docker.app/Contents/Resources/bin/docker
"$DOCKER" compose -f docker-compose.local-oidc.yml up -d keycloak
```

本機設定為：

```text
issuer:   http://127.0.0.1:8080/realms/aqua-local
JWKS:     http://127.0.0.1:8080/realms/aqua-local/protocol/openid-connect/certs
audience: aqua-research-api
```

## 2. 執行驗收

```sh
./.venv/bin/python run_local_oidc_acceptance.py
```

腳本會讀取被 `.gitignore` 排除的角色密碼 fixture，並暫時產生被 `.gitignore` 排除的 `local-oidc/local-secrets.json`，再以兩個版本的 secret 檔重新載入設定。輸出只保存 secret SHA-256 fingerprint，不保存 secret 明文。

驗收內容：

- Keycloak discovery 可連線。
- RS256 Bearer token 可以取得 `/api/v1/me`。
- 簽章被竄改的 token 回 401。
- `analyst` 不可匯入資料；`importer` 可以執行 preflight。
- 不同 `project_id` 的使用者無法讀取另一 project 的 import detail。
- local secret v1/v2 reload fingerprint 不同，證明 rotation fixture 生效。
- `scientific_release_locked` 維持 `true`。

驗收證據會寫入 `docs/p4_local_oidc_acceptance_20261205.json`。該證據的 scope 必須保持 `LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE`。

React 前台的瀏覽器端到端證據另存於 `docs/p4_local_oidc_frontend_acceptance_20261205.json`；它確認前台使用 Authorization Code + PKCE、以 Bearer token 呼叫 API，且登出後回到登入畫面。

角色權限的 Playwright 瀏覽器驗收執行：

```sh
cd frontend
npm run test:e2e
```

前提是本機 Keycloak、OIDC API 8000 與 Vite 5173 已啟動；結果證據為 `docs/p4_local_oidc_role_e2e_20261205.json`。目前六個角色（viewer/importer/analyst/pi/qc_reviewer/system_admin）在 Chrome 桌面與 iPhone 13 模擬 viewport 共 12 個案例均通過，並檢查手機版無水平溢位；另有 API 403／跨 project 404 負向測試，且不把前端 disabled 視為安全邊界，API 仍會再次驗證 Bearer token 與 project scope。CI workflow 位於 `.github/workflows/role-permission-acceptance.yml`。

Playwright 從 `storage/local_test_fixtures/role-fixtures.json` 讀取執行時帳密；該檔案由上述 generator 產生且不會提交到 repository。

## 3. 限制

- 本機 Keycloak 使用 HTTP 與 password grant，只為可重現的測試 fixture；正式部署必須使用 HTTPS、正式 IdP、正式 client flow 與 AWS Secrets Manager。
- `SECRET_PROVIDER=local_file` 只在 `SYNTHETIC_MODE=true` 可用；`SYNTHETIC_MODE=false` 仍強制 `SECRET_PROVIDER=aws_secrets_manager`。
- 任何本機 OIDC token、合成資料、模型結果都不能解除科研發布鎖定。
