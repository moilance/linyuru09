# P1 路由／角色／方法對照

| Route | Capability | Role gate | 目前方法／狀態 |
| --- | --- | --- | --- |
| `GET /api/v1/health` | health | none | 回報 DB scheme、synthetic、worker 狀態 |
| `GET /api/v1/dashboard` | read | viewer+ | 只統計 observations；不產生科研 KPI |
| `POST /api/v1/imports/preflight` | import | importer+ | Pandas 讀 CSV/XLSX；hash、macro/formula/path/size 檢查 |
| `POST /api/v1/imports/{id}/submit` | import | importer+ | mapping、UTC、unit、numeric、QC、source row、dedupe |
| `POST /api/v1/iot/events` | import | importer+ + device token | Pydantic common event；server scope；persist-before-ACK |
| `GET /api/v1/observations/series` | read | viewer+ + farm scope | DB query → Plotly JSON；`connectgaps=false` |
| `POST /api/v1/snapshots/freeze` | freeze | pi/qc reviewer/system admin | QC_PASS、獨立核准者、manifest hash |
| `POST /api/v1/analysis-jobs` | jobs | analyst/pi/system admin | durable `QUEUED` job；HTTP 不跑研究引擎；202 |
| `GET /api/v1/analysis-jobs/{id}` | read | viewer+ | job state；不把 queued 當研究結果 |

角色 scopes：`X-Project-ID` 必須與資源相同；`X-Farm-ID` 可縮小讀取與凍結範圍；device 的 farm／pond／cycle 由伺服器資料表綁定，不接受 payload 提權。正式環境應以 OIDC／session token 取代 P1 的 local header adapter，並加上 PostgreSQL RLS。

研究方法對接不是任意模型下拉選單：P2 worker 從 frozen snapshot 的研究方案與 registry 讀取 allow-listed engine entrypoint；Aim 1／Aim 2／Aim 3 既有程式仍在 `vendor/research_engine`，未由 P1 HTTP handler 直接執行。

