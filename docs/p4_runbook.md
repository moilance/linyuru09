# P4 正式部署 Runbook

## 1. 建立 runtime secret

AWS Secrets Manager 的 `SecretString` 使用 JSON object，至少包含：

```json
{
  "DATABASE_URL": "postgresql+psycopg://aqua_app:<runtime-password>@<postgres-host>:5432/aqua_research",
  "CELERY_BROKER_URL": "amqps://<rabbit-user>:<rabbit-password>@<rabbit-host>:5671/<vhost>",
  "CELERY_RESULT_BACKEND": "rpc://",
  "METRICS_AUTH_TOKEN": "<random-monitoring-token>"
}
```

不要把這個 JSON 寫入 repository、Docker image、一般環境檔或 application log。IAM runtime identity 只授予指定 secret 的 `secretsmanager:GetSecretValue`；若使用 customer-managed KMS key，另授予最小範圍 `kms:Decrypt`。AWS Secrets Manager 的 `GetSecretValue` 需要該 permission，且應避免把 secret 放進 request log。[AWS `get_secret_value` reference](https://docs.aws.amazon.com/boto3/latest/reference/services/secretsmanager/client/get_secret_value.html)

## 2. Production environment

只設定非秘密的部署設定：

```sh
export SYNTHETIC_MODE=false
export AUTH_MODE=oidc
export SECRET_PROVIDER=aws_secrets_manager
export SECRET_MANAGER_SECRET_ID=aqua-research/prod/runtime
export AWS_REGION=ap-northeast-1

export OIDC_ISSUER_URL=https://idp.example.com/realms/aqua
export OIDC_JWKS_URL=https://idp.example.com/realms/aqua/protocol/openid-connect/certs
export OIDC_AUDIENCE=aqua-research-api
export OIDC_ROLE_CLAIM=roles
export OIDC_PROJECT_CLAIM=project_id
export OIDC_FARM_CLAIM=farm_id

export P4_SECURITY_HEADERS_ENABLED=true
export P4_HSTS_ENABLED=true
export P4_BACKUP_ENCRYPTION_REQUIRED=true
```

production 不應設定 `JWT_HS256_SECRET`、`DATABASE_URL`、`CELERY_BROKER_URL` 或 `METRICS_AUTH_TOKEN`；它們由 AWS secret 解析。若 secret、OIDC issuer/JWKS/audience 或 PostgreSQL 缺失，服務必須拒絕啟動。

## 3. Migration and service startup

由 migration-admin 執行 Alembic；API/Celery 使用 `aqua_app` runtime role：

```sh
DATABASE_URL=postgresql+psycopg://<migration-admin>:<admin-password>@<postgres-host>:5432/aqua_research \
  ./.venv/bin/alembic upgrade head

./.venv/bin/python run_p1.py
./.venv/bin/celery -A backend.p3_celery.celery_app worker --loglevel=INFO --queues=aqua-research --concurrency=1
P3_SCHEDULER_ENABLED=true ./.venv/bin/python run_p3_scheduler.py
./.venv/bin/python run_p3_watchdog.py
```

Migration-admin 與 runtime role 必須是不同的 PostgreSQL role；runtime role 不得是 superuser、不得有 `BYPASSRLS`、不得有 DDL 權限。

## 4. Monitoring

Prometheus scrape：

```text
GET /metrics
X-Metrics-Token: <secret value from the monitoring integration>
```

必須監測：HTTP 5xx、401/403、API latency、Celery queue backlog、job stale heartbeat、outbox pending age、PostgreSQL connection pool、backup age／checksum／restore drill 結果。`aqua_scientific_release_lock` 必須持續為 `1`，直到 PI／科研 release 流程另行核准。

## 5. Backup and restore drill

```sh
./.venv/bin/python run_p4_backup.py --output-dir /secure/backup/staging
```

`run_p4_backup.py` 會建立 PostgreSQL custom-format dump 與不含秘密的 manifest，並在本機有 `pg_restore` 時執行 `--list` 檢查。正式環境還必須將輸出送到加密 object storage／KMS、設定 retention、異地複本，並定期在隔離資料庫執行 restore drill，記錄 RPO/RTO。

## 6. P4 security acceptance

- 不帶 token、簽章錯誤、issuer/audience 錯誤、過期 token：均為 401。
- OIDC role 不在 allow-list、缺少 project claim：均為 401。
- 兩個 project 的 JWT 不可跨 project 讀取、INSERT、UPDATE、DELETE。
- Secret Manager 不可用或 secret key 缺失：production 不啟動。
- `CELERY_TASK_ALWAYS_EAGER=true`：production 不啟動。
- backup 檔案 checksum 與 `pg_restore --list` 通過。
- 所有研究輸出維持 `SYNTHETIC_ONLY`／release false；P4 不授予科研發布權限。
