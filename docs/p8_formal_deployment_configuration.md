# P8 正式部署設定準備

- 基線：P7 已合併至 `main`，merge commit `6828383dfeb58caf30904f391925c984f689ed93`
- 狀態：**CONFIGURATION-PENDING / RELEASE LOCKED**
- 費用邊界：本文件只建立設定模板與驗收順序，不建立付費雲端資源，也不要求把正式 secret 放入 repository。

## 必須由部署方提供的設定

### 1. 正式 IdP

- issuer URL（HTTPS）
- JWKS URL（HTTPS）
- API audience
- role claim、project claim、farm claim 的實際名稱與 claim mapping
- 前端 Authorization Code + PKCE client、redirect URI、logout URI
- IdP client 是否限制正式前端 origin

IdP 的登入驗收要確認：RS256／JWKS 驗證、issuer、audience、exp／clock skew、角色 allow-list，以及 project／farm scope 不可由一般 header 覆寫。

### 2. AWS Secrets Manager

- AWS region
- secret 名稱或 ARN（`SECRET_MANAGER_SECRET_ID`）
- API／Celery runtime IAM role
- migration-only IAM role
- 若使用 customer-managed KMS：只授予指定 key 的 `kms:Decrypt`

Secret payload 至少需要由 Secret Manager 提供 `DATABASE_URL`、`CELERY_BROKER_URL`、`CELERY_RESULT_BACKEND` 與 `METRICS_AUTH_TOKEN`。實際 secret value 不得進入 Git、Docker image、一般環境檔、request log 或驗收文件。

最小權限方向：runtime role 只需讀取指定 secret；migration role 才能執行 Alembic；兩者不得共用 PostgreSQL superuser 或 database owner。

### 3. PostgreSQL／RabbitMQ

- PostgreSQL migration-admin 連線與 `alembic upgrade head` 執行窗口
- PostgreSQL `aqua_app` runtime role，`NOSUPERUSER`、`NOBYPASSRLS`、非 table owner
- 以 project context 實測 RLS 與跨 project 404／0 rows
- RabbitMQ TLS `amqps://` endpoint、vhost、runtime user、queue policy
- Celery worker、scheduler、watchdog 的獨立 process／部署單位

### 4. 備份、還原與監控

- 加密 object storage bucket／prefix
- KMS key ARN、backup writer role、restore operator role
- 隔離 restore database 與定期 restore drill 排程
- metrics scraper、告警路由與 on-call 收件人
- 必須監控 HTTP 5xx、401/403、latency、Celery backlog、stale heartbeat、outbox age、DB pool、backup age/checksum、`aqua_scientific_release_lock`

## 設定順序

1. 建立 IdP client 與 claim mapping，先以正式 domain 的 redirect URI 驗證 discovery／JWKS。
2. 建立 Secret Manager secret 與 IAM role；以 dry-run 讀取確認，不輸出 payload。
3. 由 migration role 套用 Alembic，確認 head 與 runtime role 權限。
4. 啟動 PostgreSQL、RabbitMQ、Celery worker、scheduler、watchdog，再做 broker handshake。
5. 配置加密 backup 與隔離 restore drill。
6. 配置 metrics scrape／告警並觸發一次失敗工作、stale job、broker unavailable 演練。
7. 執行：

   ```sh
   ./.venv/bin/python run_p7_preflight.py --json
   ```

8. 只有 preflight 全部 READY、正式資料集完成 provenance／verification、PI 審查完成，才可進入正式資料切換審查。P7 不提供自動發布 mutation API。

## 明確禁止事項

- 不把 HS256、synthetic headers、local secret file、SQLite、wildcard CORS 或 Celery eager mode 帶入正式部署。
- 不以 `P7_*_VERIFIED=true` 取代實際驗收證據；這些旗標只能由部署 pipeline 在 evidence 通過後注入。
- 不將 `SYNTHETIC_ONLY` 結果、model card 或 Plotly 圖表宣稱為正式科研成果。
- 不在尚未取得正式 IdP／Secret Manager／資料集與授權核准前切換 release flags。

## 目前阻擋

尚未提供正式 IdP issuer／JWKS／audience、AWS Secret Manager secret ARN／IAM policy、正式 PostgreSQL／RabbitMQ endpoint、KMS backup destination、monitoring/on-call 與 formal dataset。因此目前只完成設定準備，正式部署與科研結果發布仍維持 `BLOCKED`、`RELEASE LOCKED`。
