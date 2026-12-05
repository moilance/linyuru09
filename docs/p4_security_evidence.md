# P4 生產安全、備份與可觀測性證據

## 結論

P4 已完成程式與本地 runtime 驗收。production 設定不再接受 HS256 或環境變數 secrets；必須使用 OIDC 與 AWS Secrets Manager。科研結果仍維持 `SYNTHETIC_ONLY`、`scientific_release=false`、`prediction_release=false`。

## 已實作

- `backend/p4_secrets.py`：AWS Secrets Manager JSON secret adapter；不記錄 secret payload，缺少 secret ID／boto3／secret key 時 fail-closed。
- `backend/p4_oidc.py`：PyJWT `PyJWKClient` 驗證 IdP JWKS；限制 RS/ES 演算法、issuer、audience、`sub`／`iat`／`exp`、role、project scope。
- `backend/p1/config.py`：`SYNTHETIC_MODE=false` 時強制 `AUTH_MODE=oidc`、`SECRET_PROVIDER=aws_secrets_manager`、PostgreSQL、明確 CORS、非 eager Celery、OIDC 設定與 metrics token。
- `backend/p4_observability.py`：Prometheus request counter／latency、request ID、JSON request log、scientific release lock gauge。
- `backend/p1/app.py`：`/metrics` endpoint、安全 headers、P4 health metadata。
- `run_p4_backup.py`：PostgreSQL custom-format backup、SHA-256 manifest、`pg_restore --list` integrity check；SQLite fallback 直接拒絕作為 production backup。

## 實際測試結果

```text
P0–P4 regression:
23 passed, 2 warnings

P4 security tests:
6 passed, 2 warnings

pip check:
No broken requirements found

production AUTH_MODE=jwt_hs256 + SECRET_PROVIDER=env:
RuntimeError: P4 production requires AUTH_MODE=oidc; HS256 is test-only.

production SECRET_PROVIDER=aws_secrets_manager without SECRET_MANAGER_SECRET_ID:
fail-closed with SECRET_MANAGER_SECRET_ID error

OIDC local RS256 claims:
signature, issuer, audience, expiry, role and project scope verified

live API health:
database_mode=postgresql
metrics_available=true
scientific_release_locked=true

live /metrics:
aqua_http_requests_total emitted
aqua_scientific_release_lock 1.0

security headers:
X-Request-ID
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
Referrer-Policy: no-referrer
```

## Backup runtime evidence

在本地 PostgreSQL 16.16 容器執行 custom-format `pg_dump` 成功：

```text
file: /private/tmp/p4_backups/aqua_research_20261205.dump
size: 39 KB
sha256: 8cd5085de1ff1b85716ee865e26731bc38fa367b8c00490668ed0214ff15feb6
pg_restore --list: passed
TOC entries: 94
```

備份只保存於本機暫存路徑，未提交到 repository；正式環境仍須接上加密 object storage／KMS、異地複本與定期 restore drill。

## 尚待正式外部環境驗收

- 真實 OIDC IdP discovery、JWKS rotation、token revocation／session policy。
- AWS IAM least-privilege、Secrets Manager rotation、CloudTrail audit 與 secret cache policy。
- 加密異地 backup retention、restore drill、RPO/RTO 證據。
- Prometheus／Alertmanager 或雲端監控的實際告警與 on-call 演練。

