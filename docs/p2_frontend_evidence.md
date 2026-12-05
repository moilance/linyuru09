# P2 第二階段前台整合證據

本階段把 API 已驗證的研究結果接到 React／TypeScript 前台；前端不建立或硬編碼研究數值。

## API contract

研究工作頁從以下端點讀取：

- `GET /api/v1/analysis-jobs`：取得 job 狀態與時間。
- `GET /api/v1/analysis-jobs/{job_id}/research`：取得 worker 已回寫的 report、model card 摘要、metrics、verifier 結果與 Plotly figure JSON。
- `GET /api/v1/observations/series`：維持 P1 來源觀測時間序列圖。

研究端點只接受已 `SUCCEEDED` 且 `SYNTHETIC_ONLY`／release lock 通過的結果；尚未完成的 job 只顯示等待狀態，不產生空的科研圖表。

## React output

`frontend/src/App.tsx` 的「研究工作」頁已呈現：

- job status、created／claimed time
- `DATABASE=ok`、checked files、最大機率重建誤差
- 由 API `metrics.csv` 實際 rows 生成的 Plotly Brier score 圖
- 18 張 model card 摘要與 feature tags
- report 的 trajectory、field windows、model comparisons 與 worker elapsed
- `SYNTHETIC_ONLY`、`RELEASE STATE LOCKED`、不可發布提示

## 實際瀏覽器驗證（2026-12-05）

使用本機 FastAPI 與 Vite 開發服務載入實際成功 job `job_8f7f46f0965a47968f96663c3a02dcc2`：

```text
job status: SUCCEEDED
database integrity: ok
max reconstruction error: 2.11e-15
checked files: 24
metric rows: 54
model cards: 18
origin: SYNTHETIC_ONLY
scientific release: LOCKED
```

瀏覽器 console errors/warnings：0。當時 in-app viewport 為 618px 寬，`document.documentElement.scrollWidth` 同為 618px，沒有水平溢出。

## 建置回歸

```text
PYTHONDONTWRITEBYTECODE=1 ./.venv/bin/python -m pytest -q tests tests_p1 tests_p2
13 passed, 2 warnings in 24.55s

cd frontend && npm run build
vite build exit 0
```

兩個 warning 是 FastAPI 既有 `on_event` deprecation，不影響測試通過。Vite 仍提示 Plotly bundle 大於 500 kB；下一階段可做 dynamic import／chunk splitting，但不影響目前功能驗收。

## Design gate 限制

已執行 tasteskill gate：

```text
GATE: ERROR
```

gate 內部的 headless Chrome 啟動失敗，因此 copy／consistency／layout check 沒有產生報告。依 gate 指示不重跑；改以實際 in-app browser 驗證研究頁：API 內容可見、Plotly toolbar 可見、console errors/warnings 為 0、618px viewport 無水平溢出。這項 gate 限制不被標記為功能通過。
