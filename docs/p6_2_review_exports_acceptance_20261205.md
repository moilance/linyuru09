# P6.2 PI 審查與研究草稿匯出驗收

日期：2026-12-05  
範圍：PI 審查決策、研究結果 API、CSV／PDF 草稿匯出、React 前台操作

## 已完成

- `POST /api/v1/analysis-jobs/{job_id}/review` 僅允許 `pi` 角色。
- PI 不得審查自己建立的研究工作。
- 每一個已驗證研究工作只接受一次決策；決策寫入 `review_decisions` 後不可覆寫。
- 審查決策保存 reviewer、時間、理由與研究結果 hash。
- 審查通知寫入 project-scoped notification center。
- `GET /api/v1/analysis-jobs/{job_id}/exports.csv` 由資料庫研究結果產生 UTF-8 CSV。
- `GET /api/v1/analysis-jobs/{job_id}/exports.pdf` 由同一研究結果產生可攜式 PDF 草稿。
- 匯出保留 provenance、sample、method、verification、limitations、review 與 metrics；metrics 來源與 Plotly 圖表相同。
- React 研究頁加入 PI 審查、CSV／PDF 下載，其他角色維持唯讀。
- 所有審查與匯出仍顯示 `SYNTHETIC_ONLY`、`scientific_release=false`、`prediction_release=false`、`LOCKED`。

## 自動化證據

| 檢查 | 結果 |
|---|---:|
| P6.2 API／匯出測試 | 3 passed |
| 後端完整測試（tests、tests_p1、tests_p2、tests_p3、tests_p4、tests_p6） | 34 passed |
| 前端 Vitest | 5 passed |
| TypeScript／Vite production build | passed |

## 尚待本機服務啟動後執行

截至本紀錄建立時，`127.0.0.1:8000` 與 `127.0.0.1:5672` 沒有服務監聽，因此尚未把本階段標示為 PostgreSQL／RabbitMQ runtime 通過。下一次本機服務恢復後，需補做：

1. Alembic `0005_p6_review_decisions` migration。
2. PostgreSQL RLS 對審查紀錄的同 project／跨 project 查詢驗證。
3. OIDC PI 審查、不可覆寫、通知與 CSV／PDF 下載實機流程。
4. Chromium 中六角色的研究頁權限與手機版下載操作。

科研輸出在完成正式資料、模型驗證、PI 審查及發布治理前，維持不可發布。
