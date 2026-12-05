# P7 研究結果發布閘門與部署前安全驗收

- 日期：2026-12-05（Asia/Taipei）
- 範圍：研究結果發布閘門、正式資料切換前檢查、部署前安全驗收
- 基線：P6.3 已合併的 `main`
- 目前結論：**BLOCKED / SYNTHETIC_ONLY / RELEASE LOCKED**

## 本階段實作

- `GET /api/v1/analysis-jobs/{job_id}/release-gate` 是 project-scoped、唯讀的發布閘門。
- 閘門會檢查資料來源、研究工作狀態、PI 最新決策、版本鏈 current revision、輸出驗證、來源追溯、科研／預測 release flags，以及正式部署安全條件。
- P7 沒有發布 mutation API；`can_publish` 固定為 `false`，PI `APPROVE` 不會自動解鎖科研結果。
- `run_p7_preflight.py` 會檢查正式資料模式、OIDC、AWS Secret Manager、PostgreSQL、RabbitMQ/Celery、HTTPS IdP、metrics token、非 eager 執行、加密備份、安全標頭、CORS、RLS runtime、backup/restore、監控告警與正式資料切換核准。
- CLI 與 API 均只輸出安全的設定類別與驗收狀態，不輸出 secret value、token 或資料庫密碼。

## P7 判定規則

目前 P2 研究引擎只產生 `origin=SYNTHETIC_ONLY`、`scientific_release=false`、`prediction_release=false` 的合成研究草稿。因此即使草稿完成驗證並獲 PI `APPROVE`，`DATA_ORIGIN` 仍會阻擋閘門，結果維持 `BLOCKED`、`RELEASE LOCKED`。

正式資料切換要同時具備明確的 formal dataset origin、可追溯輸出、驗證證據、PI 審查、最新版本，以及正式執行環境安全驗收。未知或缺少的 origin 不會被推定為正式資料。

## 驗收證據

本次已完成的驗收：

- P7 unit/API/preflight：`4 passed`；P1-P6 加 P7 後端完整回歸：`39 passed`。
- 本機 P7 API（8001，非 superuser PostgreSQL runtime role）對 `job_7cd6bc87021e4a7da8649d8e728cf5a6` 回傳 HTTP 200、`status=BLOCKED`、`can_publish=false`、`release_state=LOCKED`。
- 該 job 的 PI `APPROVE` check 為 `PASS`，但 `DATA_ORIGIN=SYNTHETIC_ONLY` 為 `BLOCKED`；正式 OIDC／Secret Manager／加密備份／security headers 也未被誤判為通過。
- 跨 project release-gate 負向測試回傳 HTTP 404。
- PostgreSQL：`0006_p6_revision_links (head)`；`aqua_app` 為 `rolsuper=false`、`rolbypassrls=false`；`analysis_jobs`、`notifications`、`review_decisions` 的 `relrowsecurity=true`、`relforcerowsecurity=true`。
- RabbitMQ：container `healthy`、`rabbitmq-diagnostics -q ping` 成功；Celery `inspect ping` 回傳 `1 node online / pong`。
- 本機 backup：PostgreSQL custom format，49,095 bytes，`pg_restore --list` 122 個 TOC entries；SHA-256 `8eb04df09b93ed72c1a11874d873cb885e9a7b3699ec9e7a0d42d17f9c74b820`。隔離 restore database 驗證 `alembic=0006_p6_revision_links`、`analysis_jobs=4`、public tables=18，驗收後已清理。
- API metrics：`aqua_scientific_release_lock 1.0`；P7 release-gate 200 與跨 project 404 request counter 均可觀測。
- 本機執行 `run_p7_preflight.py --json` 正確回傳 `BLOCKED`，並列出 synthetic／本機 secret provider／SQLite fallback／缺少正式 runtime evidence 等阻擋碼。
- GitHub Actions clean runner：[#58](https://github.com/moilance/linyuru09/actions/runs/47535574945) `success`；backend/API、frontend unit/build、Keycloak、OIDC API、Chromium Playwright E2E 與清理步驟均成功。

## 尚未宣稱通過

- 沒有正式資料集、正式 IdP、AWS Secret Manager secret/IAM、加密 object storage/KMS、正式監控告警與 production host，因此不宣稱已完成正式部署或正式科研發布。
- 本階段不會把合成資料、模型卡或 Plotly 圖表包裝成可發布的科研成果。
- GitHub Actions clean runner 已通過本次 PR；這仍不等同正式雲端 IdP、Secret Manager 或正式資料發布驗收。
