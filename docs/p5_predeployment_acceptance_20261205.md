# P5 正式部署前驗收紀錄

- 日期：2026-12-05（Asia/Taipei）
- Repository：`moilance/linyuru09`
- 驗收基線：`main` @ `6aa3074de7aca7498a49a19b508a4e2b0efa266f`
- 範圍：免費、非雲端的部署前程式與 CI 驗收
- 結論：**CODE-READY / CLOUD-CONFIGURATION-PENDING**

## 已通過

- `main` branch protection：啟用；required check 為 `role-permissions`。
- 合併後 GitHub Actions：[run 47516278429](https://github.com/moilance/linyuru09/actions/runs/47516278429)：`success`。
- 合併後 workflow：後端/API 負向測試、frontend unit/build、執行時 OIDC fixture、Playwright Chromium、Keycloak、OIDC API、瀏覽器角色 E2E 與清理步驟均成功。
- 最新 `main` tracked-file 掃描：未發現本機 `local-secrets.json`、Keycloak generated realm、role fixture 或 `.env` 檔案。
- 敏感值掃描：未發現固定測試密碼、舊 dev credential literal、AWS access key 或 private key pattern。
- npm registry audit：394 個依賴，`info=0`、`low=0`、`moderate=0`、`high=0`、`critical=0`。
- runtime secret gates：PostgreSQL、RabbitMQ、Keycloak 密碼要求由環境變數注入；程式未提供可複製的公開預設值。
- 科研放行鎖：研究 worker 與 API 仍強制 `SYNTHETIC_ONLY`、`scientific_release=false`、`prediction_release=false`；observability 保留 `aqua_scientific_release_lock`。

## 本次本機增量驗收

- Docker Desktop Compose：PostgreSQL、RabbitMQ、Keycloak 均為 `healthy`；Keycloak healthcheck 已對準 management port 9000，OIDC discovery 可讀。
- PostgreSQL migration：`alembic_version=0003_p3_runtime_role`。
- runtime role：`aqua_app` 為 `rolsuper=false`、`rolbypassrls=false`；以 project `P3-RLS-A2` 查詢只能得到 A scope，`P3-RLS-B2` 回傳 0 rows。
- RabbitMQ／Celery：`celery inspect ping` 回傳 `1 node online`、`pong`；worker 以 `aqua-research` queue 啟動。
- scheduler：`LEADER_ACTIVE`、`pending=0`、`failed_attempts=0`、`celery_available=true`。
- watchdog：`OK`、`scanned=2`、`stale_failed=0`、`timeout_seconds=1`。
- FastAPI：以 `aqua_app` runtime role 啟動 8000；`GET /api/v1/operations/status` 回傳 project scope、job/outbox、scheduler、P4 health 與 release lock。
- frontend：backend/security tests `13 passed`；frontend unit tests `5 passed`；production build 通過；六角色 Chrome／iPhone 13 E2E `12 passed`。
- UI：新增明亮的「運維驗收」工作區，數值全部來自 API；文案改為直接呈現資料來源、scope、服務狀態與 `release LOCKED`。

## 本機 backup／restore drill

- PostgreSQL source：本機 Docker container `researchplateform-postgres-1`。
- backup format：custom-format `pg_dump`，39,696 bytes。
- `pg_restore --list`：通過，105 個 TOC entries。
- SHA-256：`88d405a5e04068081db5bee6a72d545f616d1ac66a1135ec61f83476da502faf`。
- restore validation：`alembic_version=1`、public tables `16`、`analysis_jobs=2`。
- 一次性 restore database 已清理；backup 暫存於本機 `/private/tmp` 暫存目錄，未提交 repository。
- 本次是零付費本機演練；本機 compose 的 `aqua` 為測試 superuser，正式環境仍必須使用非 superuser runtime role、加密 object storage／KMS 與隔離 restore database。

## 監控／告警 drill

- `tests_p3/test_infrastructure.py` + `tests_p4/test_p4_security.py`：**12 passed，2 warnings**。
- stale heartbeat：watchdog 將過期 `RUNNING` job fail-closed 為 `FAILED`，保留 `WATCHDOG_STALE`，不產生科研結論。
- broker unavailable：outbox 保持 `PENDING`，scheduler lease 維持 single-holder 行為。
- production guard：HS256、環境變數 secret、local secret file provider 與 SQLite backup 均 fail-closed。
- 本機 API `/metrics`：HTTP request counters 已輸出；`aqua_scientific_release_lock 1.0` 已觀測。
- 未接入 Alertmanager／雲端 on-call，因此本次驗收的是可被 scraper 讀取的告警訊號，不宣稱已完成外部通知投遞。

## 尚未宣稱通過

- 正式 IdP issuer、JWKS URL、audience 與 production client 尚未提供，因此未執行正式 OIDC 雲端登入驗收。
- AWS Secrets Manager secret 名稱、IAM policy 與 rotation schedule 尚未提供，因此未執行正式雲端 secret rotation 驗收。
- 正式備份儲存、跨區還原、監控告警與 production host 尚未配置，因此本紀錄不代表正式部署完成。

## 放行判定

目前 `main` 可作為下一階段部署候選版本；研究結果仍不可發布。本機 backup／restore 與監控訊號演練通過，但正式上線前仍需由部署環境提供 IdP、Secret Manager、加密備份、Alertmanager／on-call 與權限設定，並以相同驗收矩陣重跑 production acceptance。
