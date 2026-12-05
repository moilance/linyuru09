# 智慧水產養殖科研與風險預測平台

目前工作區同時保留既有的 SQLite 靜態 MVP 與新的獨立 P1 平台。新的平台符合本次要求：React + TypeScript + SCSS + Vite 前端、FastAPI + PostgreSQL-first + Pandas/NumPy + Plotly 後端；舊版路由與測試不刪除，避免破壞既有研究快照驗收。

## P0／P1 入口

P0 盤點與限制在 [docs/p0_inventory.md](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p0_inventory.md)，P1 證據表在 [docs/p1_evidence.md](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p1_evidence.md)。原科研工作包以唯讀方式保留於 [vendor/research_engine](/Users/lance/Documents/ChatGPT/Research%20Plateform/vendor/research_engine)，研究計畫、主提示詞、registry 與驗收矩陣保留於 [reference/20261205](/Users/lance/Documents/ChatGPT/Research%20Plateform/reference/20261205)。

### 啟動 P1 API（SQLite local test fallback）

```sh
source .venv/bin/activate
pip install -r requirements-p1.txt
python run_p1.py
```

API 文件：<http://127.0.0.1:8000/api/docs>。這個本機 fallback 只用來跑 P1 合成驗收，不代表 PostgreSQL 已經實機通過。

### 啟動 React 前端

```sh
cd frontend
npm install
npm run dev
```

開啟 <http://127.0.0.1:5173/>。介面所有觀測數值都由 `/api/v1` 查詢取得；沒有資料時顯示空狀態，不用前端硬編碼科研結果。

### PostgreSQL

```sh
cp .env.example .env
docker compose -f docker-compose.p1.yml up -d postgres
DATABASE_URL=postgresql+psycopg://<user>:<password>@127.0.0.1:5432/aqua_research alembic upgrade head
```

P1 fallback 模式不依賴 Celery/RabbitMQ；`POST /api/v1/analysis-jobs` 仍只建立可重啟、可冪等的 durable job。P3 已加入 database outbox 與 Celery dispatch seam，但 HTTP request 永遠不直接執行研究引擎。

### P2 合成研究 worker（本機驗證）

P2 已提供獨立的合成研究 worker。它會從 `QUEUED` job 取出一筆工作，執行保留的原科研引擎 `integrated.py demo`，再以 `verify_outputs.py` 驗證輸出；結果永遠標記 `SYNTHETIC_ONLY` 且不可發布。

```sh
SYNTHETIC_MODE=true python run_p2_worker.py --job-id <JOB_ID>
```

完整邊界與測試證據見 [docs/p2_evidence.md](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p2_evidence.md) 與 [docs/p2_worker_runbook.md](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p2_worker_runbook.md)。

P2 前台整合證據見 [docs/p2_frontend_evidence.md](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p2_frontend_evidence.md)：研究工作頁由 API 讀取 verified metrics、model cards 與 Plotly figure，不在前端硬編碼科研結果。

### P3 基礎設施與正式權限

P3 已加入 PostgreSQL/RabbitMQ Compose、Celery task 設定、database outbox、scheduler leader lease、watchdog、runtime app role 與 PostgreSQL RLS migration。Docker 實機驗收與限制見 [docs/p3_runtime_acceptance_attempt_20261205.md](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p3_runtime_acceptance_attempt_20261205.md) 及 [docs/p3_infrastructure_runbook.md](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p3_infrastructure_runbook.md)。

### P4 生產安全與可觀測性

P4 已加入 AWS Secrets Manager adapter、production fail-closed config、OIDC RS/ES JWT + JWKS 驗證、Prometheus `/metrics`、request ID／安全 headers，以及 PostgreSQL custom-format backup／checksum／restore-list 工具。P4 證據見 [docs/p4_security_evidence.md](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p4_security_evidence.md)，部署操作見 [docs/p4_runbook.md](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p4_runbook.md)。正式部署仍須填入實際 IdP、AWS secret ARN/名稱、IAM policy 與加密備份目的地；合成資料 release lock 不變。

若不使用任何雲端或付費資源，可用本機 Keycloak 驗證登入、角色／project 隔離與 secret rotation fixture：

```sh
export KC_BOOTSTRAP_ADMIN_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
export AQUA_E2E_TEST_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
./.venv/bin/python scripts/generate_local_oidc_fixtures.py
DOCKER=/Applications/Docker.app/Contents/Resources/bin/docker
"$DOCKER" compose -f docker-compose.local-oidc.yml up -d keycloak
./.venv/bin/python run_local_oidc_acceptance.py
```

詳細限制與測試範圍見 [docs/p4_local_oidc_runbook.md](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p4_local_oidc_runbook.md)。此路徑明確標示為 `LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE`，不代表正式 AWS／IdP 驗收。

React 前台已接上 Authorization Code + PKCE；瀏覽器驗收證據見 [docs/p4_local_oidc_frontend_acceptance_20261205.json](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p4_local_oidc_frontend_acceptance_20261205.json)。

角色權限 E2E 以 Playwright 驗證 viewer/importer/analyst/pi/qc_reviewer/system_admin 的操作狀態：

```sh
cd frontend
npm run test:e2e
```

驗收紀錄見 [docs/p4_local_oidc_role_e2e_20261205.json](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p4_local_oidc_role_e2e_20261205.json)。

同一套 CI 也會執行 `tests_p4/test_role_api_negative.py` 的 API 403／跨 project 404 負向測試，並在 GitHub Actions 中啟動本機 Keycloak、OIDC API 與 Chromium。

### P7 發布閘門與部署前安全驗收

P7 新增唯讀的 `GET /api/v1/analysis-jobs/{job_id}/release-gate` 與 `run_p7_preflight.py`。發布閘門會檢查資料來源、PI 審查、版本鏈、輸出驗證、來源追溯、release flags 與正式部署安全條件；preflight 會檢查 OIDC、AWS Secret Manager、PostgreSQL、RabbitMQ/Celery、加密備份、RLS／還原／監控證據與正式資料切換核准。P7 沒有發布 mutation API，`can_publish` 維持 `false`。本階段驗收證據見 [docs/p7_release_gate_security_acceptance_20261205.md](/Users/lance/Documents/ChatGPT/Research%20Plateform/docs/p7_release_gate_security_acceptance_20261205.md)。

## P1 已實作邊界

- 人工 CSV／無巨集 XLSX preflight、原始檔案 SHA-256、來源列、欄位 mapping 與受控保存。
- IoT JSON 事件契約、device token、伺服器 scope、同一 observations 表、持久化後 ACK、重送去重與衝突 QC。
- UTC 時間、單位正規化、缺值不補零、PASS／REVIEW／REJECT、project／farm scope、角色權限與禁止上傳者自我凍結。
- PostgreSQL schema／Alembic、snapshot manifest hash、Plotly figure JSON、無資料不產生假 KPI。
- 研究工作包不改寫；新平台只由 [backend/p1/research_adapter.py](/Users/lance/Documents/ChatGPT/Research%20Plateform/backend/p1/research_adapter.py) 提供後續安全介面。

尚未宣稱完成：正式 IdP／AWS 帳號的外部連線驗收、OIDC 真實 JWKS rotation、加密異地備份 restore drill、MQTT broker、PI 科研放行、風險模型效能與管理效益。

---

## 舊版 SQLite 快照介面（保留相容性）

這個平台由 FastAPI + SQLite 後台與 Taste Skill 輕量前台組成，整合水產養殖資料上傳、統計分析、基線模型預測、IoT 感測資料接收，以及工作包科研快照展示。它使用工作包 `demo/results` 與 `demo/input/protocol.json` 的合成驗收輸出，呈現：

- 場域視窗、軌跡資格與輸入可用性
- A/B/C 與 A-E/B-E/C-E 模型比較
- 室內效果軌跡與獨立驗證
- 資料來源到離線政策回放的可追溯鏈

平台不會把合成輸出當成真實科學或養殖管理成效；工作包的 E 軌跡、Aim 1–3、資料權利、倫理與核准仍須依原始模組與 DATA_CONTRACT 驗證。上傳資料與 SQLite 預設只保存在本機，不會自動上傳雲端。

## 啟動後台

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run_server.py
```

再開啟 <http://127.0.0.1:4173/>。SQLite 預設寫入 `platform.db`，上傳檔案寫入 `storage/uploads/`。

## 後台 API

- `POST /api/upload_data`：接收 CSV、XLSX、XLS，完成檔案雜湊、欄位、缺值與重複列檢查。
- `GET /api/datasets`：列出目前 `X-Tenant-ID` 下的資料集。
- `POST /api/analyze`：產生描述統計與 Logistic Regression 二元分類基線預測，結果寫入 SQLite。
- `POST /api/iot/observations`：接收感測器時間序列 JSON。
- `GET /api/dashboard`：給前台的統一資料接口，包含科研快照、上傳資料、分析與最近 IoT 觀測。
- `GET /docs`：FastAPI 自動產生的 API 文件。

目前權限是第一版租戶邊界：以 `X-Tenant-ID` 區分養殖戶資料；尚未宣稱完成正式登入、角色權限、加密或生產部署安全控管。

## 本機預覽

若只想預覽既有前端快照，也可在專案資料夾執行：

```sh
python3 -m http.server 4173
```

再開啟 <http://127.0.0.1:4173/>。平台需要 HTTP 來源才能讀取 `data/` 內的 JSON 與 CSV。

## 資料來源

資料檔從以下工作包輸出複製到本專案的 `data/`：

`/Users/lance/Desktop/研究計劃_中興永續水產/智慧養殖科研工作包/demo/`

所有頁面中的數值都保留 `SYNTHETIC_ONLY` 來源標記。

