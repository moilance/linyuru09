# P26 Observation Quality Analytics 驗收紀錄

日期：2026-12-06（Asia/Taipei）

## 目的

把品質管理從批次層延伸到 normalized observations 層。平台依目前 project／farm scope 從資料庫統計 QC PASS、REVIEW、REJECT、缺值、變項與來源分布，並由 API 產生 Plotly 堆疊圖；前端不硬編碼科研或品質數值。

## 實作範圍

- `GET /api/v1/observations/quality-summary`
- project／farm scope 隔離，最多查詢 10,000 筆 observation。
- 返回 QC status counts、missing value count、source type counts、variable summaries 與 Plotly figure JSON。
- React 品質管理頁顯示 API-backed 品質指標、QC 分布圖與變項摘要。
- 缺值維持缺值，不補零；品質摘要不等同模型風險或管理建議。
- 回應維持 `LOCKED`、`scientific_release=false`、`prediction_release=false`。

## 驗收結果

- P26 targeted backend：4 passed，2 warnings，0.96s。
- 全量 backend regression：205 passed，26 warnings，77.62s。
- frontend unit：5 passed；production build 成功（Vite 6.4.6）。
- GitHub Actions：建立 PR 後執行。

## 放行判定

只有 API 統計、Plotly payload、project scope、缺值政策與前端建置均通過時，P26 才視為完成；不會因品質分布圖而解除科研發布閘門。
