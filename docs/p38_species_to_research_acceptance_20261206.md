# P38 物種資料集到研究結果驗收紀錄

驗收日期：2026-12-06（Asia/Taipei）  
階段：P38 使用者產品化／物種資料集資料收件流程  
環境：本機 OIDC、SQLite fallback、FastAPI、Vite、Chrome；研究結果維持不可發布。

## 本階段交付

研究工作頁現在提供四種 API 產生的合成物種資料集：白蝦、文蛤、牡蠣、大型藻類。選定物種後，可在同一個流程中：

1. 將 API 產生的 CSV 送入既有 `/api/v1/imports/preflight`。
2. 由使用者確認後呼叫既有 `/api/v1/imports/{import_id}/submit`。
3. 以既有 snapshot selection preview 驗證資料與來源 manifest。
4. 由獨立核准角色建立 FROZEN snapshot。
5. 建立既有 `/api/v1/analysis-jobs` 背景工作。
6. 由獨立 worker 寫入研究結果，再由 React 讀取 Plotly、model card、驗證狀態、lifecycle、provenance 與 release gate。

前台新增 P38 狀態軌，明確呈現「選定物種 → 資料收件 → Snapshot → Analysis job → 研究結果」。資料收件者與 snapshot 核准者仍需分離；若目前帳號是原始上傳者，前台會顯示交接原因，不繞過既有權限規則。

## 資料契約

P38 將濁度（NTU）與硝酸鹽（mg/L）納入既有 importer 變項／單位正規化，讓四種 Demo CSV 都能通過既有 preflight、標準化與 QC 收件流程。原始來源仍以唯讀 artifact 與 SHA-256 保留，前端不產生科研數值。

## 驗收證據

| 驗收項目 | 結果 |
|---|---|
| `tests_p37 tests_p38` | 7 passed |
| `frontend npm test -- --run` | 5 passed，2 test files |
| `frontend npm run build` | 通過；Vite production build 完成 |
| P38 Chrome E2E | 2 passed；含 importer → PI → worker 完整流程與手機版版面 |
| P37 產品／研究回歸 E2E | 3 passed；含產品頁、CSV 下載、獨立 worker 結果 |
| P38 研究結果狀態 | worker 回傳 `SUCCEEDED`；前台顯示 Plotly、模型卡、來源追溯與 P7 閘門 |

## 科研與發布限制

- 所有 Demo 數值來源為 API 合成資料，標示 `SYNTHETIC_ONLY`。
- snapshot 只允許研究審查用途；結果標示 `LOCKED`。
- P7 release gate 仍為唯讀，沒有自動發布能力。
- HTTP request 只建立 durable analysis job，不直接執行科研引擎；研究運算由獨立 worker 執行。

