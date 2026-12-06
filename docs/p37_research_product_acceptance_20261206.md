# P37 研究結果產品化與四種水生生物 demo 驗收

日期：2026-12-06  
環境：本機 React/Vite、FastAPI、SQLite synthetic runtime、本機 Keycloak OIDC、Chromium／mobile Chromium

## 本階段完成

P37 將「研究工作」從工程狀態頁整理成可直接操作的研究結果工作區，前台可在同一條閱讀路徑中查看：

- 四種 API 產生的合成資料集：白蝦、文蛤、牡蠣、大型藻類。
- 不同物種的學名、養殖場景、變項、觀測摘要、QC PASS、涵蓋期間與 Plotly 時間序列。
- CSV 下載；下載內容可直接作為既有資料收件流程的測試輸入。
- 分析執行狀態、研究結果摘要、模型卡與適用限制。
- 驗證狀態、研究工作生命週期、比較結果、snapshot manifest 與來源 artifact 追溯。
- 發布閘門與目前 `SYNTHETIC_ONLY / LOCKED` 狀態。

後端新增：

- `GET /api/v1/demo/species`
- `GET /api/v1/demo/species/{species_id}/csv`

四種 demo 的觀測摘要、CSV 實際列數與 QC PASS 數均由同一個 deterministic generator 產生；測試會逐一核對 metadata、Plotly trace points 與 CSV rows，避免畫面摘要與下載資料不一致。

## Demo 資料範圍

| 物種 | 科學名 | 場景 | 核心變項 |
| --- | --- | --- | --- |
| 白蝦 | `Litopenaeus vannamei` | 室外池塘 | 溶氧、水溫、鹽度 |
| 文蛤 | `Meretrix lusoria` | 潮間帶養殖區 | 鹽度、水溫、濁度 |
| 牡蠣 | `Crassostrea angulata` | 沿岸吊養 | pH、溶氧、鹽度 |
| 大型藻類 | `Gracilaria spp.` | 近岸筏式 | 水溫、硝酸鹽、鹽度 |

## 實際驗收結果

### Backend

```text
./.venv/bin/python -m pytest -q tests_p37
3 passed, 2 warnings
```

測試涵蓋四物種目錄、API 產生 Plotly figure、不可發布鎖定、CSV 欄位契約、未知 dataset 404，以及 metadata／CSV row／QC PASS 一致性。

### Frontend

```text
npm test -- --run
2 test files passed, 5 tests passed

npm run build
TypeScript/Vite build passed
```

Build 仍有 Plotly bundle 大於 500 kB 的非阻斷性提示，尚未影響功能驗收。

### Browser E2E

使用本機 OIDC 登入，實際通過 Keycloak、React、FastAPI 與 Plotly：

```text
npx playwright test e2e/product-workspaces.spec.ts e2e/research-product.spec.ts
6 passed
```

涵蓋 desktop Chrome 與 mobile Chromium。驗證內容包括：

- system admin 可區分研究工作台與平台管理。
- 研究頁能讀到四種 API demo 物種並切換至文蛤。
- 文蛤詳細頁顯示 `Meretrix lusoria` 與 Plotly 圖。
- 研究頁可看到執行詳情、模型卡、來源追溯與 `LOCKED` 發布閘門。
- 牡蠣 CSV 下載檔名為 `oyster-synthetic-demo.csv`。
- 手機版沒有因研究 hero 桌面欄位最小寬度造成按鈕不可點擊或橫向版面破壞。

未帶有效 OIDC Bearer token 的直接 API 請求仍回傳 `401 Unauthorized`；正向流程則由本機 Keycloak 登入後取得 token，沒有以前端硬編碼身份繞過權限。

## 科研狀態與限制

本階段只驗證產品流程、資料契約、來源追溯、圖表呈現與權限路徑。所有 demo 與既有本機研究結果均維持：

```text
origin = SYNTHETIC_ONLY
scientific_release = false
prediction_release = false
release_state = LOCKED
```

這些數值不是正式科研結論，也不提供現場養殖管理建議。

## 主要檔案

- `backend/p1/demo_data.py`
- `backend/p1/app.py`
- `frontend/src/App.tsx`
- `frontend/src/styles.scss`
- `frontend/e2e/research-product.spec.ts`
- `tests_p37/test_species_demo_catalog.py`
