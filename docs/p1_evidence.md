# P1 實作與測試證據

本文件只記錄可重現的工程驗收；不把合成資料當成科研結果。

## API／資料庫

| 證據 | 狀態 | 說明 |
| --- | --- | --- |
| FastAPI `/api/v1/health` | 通過 | 啟動成功；回報 `stage=P1`、SQLite local fallback、`CELERY_NOT_CONNECTED`。PostgreSQL 真機另列未測。 |
| CSV preflight → submit | 通過 | `tests_p1` 驗證 SHA-256、標準化、QC、來源列、缺值／時區／單位與重送冪等。 |
| XLSX 無巨集 | 通過 | `tests_p1` 驗證 XLSX 與 CSV 進同一契約；公式檔拒收且不執行。 |
| IoT HTTPS JSON | 通過 | `tests_p1` 驗證 token scope、持久化後 ACK、同一 observations、重送去重與衝突隔離。 |
| Plotly figure JSON | 通過 | 後端從 observation query 產生 Plotly figure；無資料不補零、不產生假 KPI。 |
| snapshot freeze／job 202 | 通過 | 獨立 PI 可凍結 QC_PASS；上傳者自我核准被拒；analysis job 回 202 且只入列。 |

## 測試命令

```sh
source .venv/bin/activate
python -m pytest -q tests tests_p1
cd frontend && npm run build
```

PostgreSQL 真機證據需另執行：

```sh
docker compose -f docker-compose.p1.yml up -d postgres
DATABASE_URL=postgresql+psycopg://aqua:<runtime-password>@127.0.0.1:5432/aqua_research \
  alembic upgrade head
```

截至本文件建立時，尚不將 Docker、Mac arm64、正式角色供應器、Celery/RabbitMQ 或研究模型結果標為通過。

## 實際執行結果（2026-12-05）

```text
PYTHONDONTWRITEBYTECODE=1 ./.venv/bin/python -m pytest -q tests_p1 tests
10 passed, 2 warnings in 1.72s

PYTHONDONTWRITEBYTECODE=1 ../../.venv/bin/python -m pytest -q  # cwd=vendor/research_engine
136 passed, 24 warnings in 57.73s

../../.venv/bin/python verify_outputs.py demo/results  # cwd=vendor/research_engine
checked_output_files=24; prediction_rows=3351; reconstruction_error=2.525757381022231e-15;
database_integrity=ok; scientific_release=false

cd frontend && npm run build
vite v6.4.6; 39 modules transformed; build exit 0

./.venv/bin/python -m pip check
No broken requirements found.

DATABASE_URL=sqlite:////private/tmp/aqua_p1_migration.sqlite3 ./.venv/bin/alembic upgrade head
Alembic 0001_p1_intake upgrade exit 0
```

瀏覽器實測 `http://127.0.0.1:5173/`：初始資料為 0 筆；按下「送出 IoT 事件」後收到 `ACCEPTED`，QC PASS 由 API 變為 2 筆，Plotly 顯示 1 個合格點，沒有瀏覽器 error log。

