# P27 Observation CSV Export 驗收紀錄

日期：2026-12-06（Asia/Taipei）

## 目的

提供研究人員取得可追溯 observation extract 的安全入口。匯出依 project／farm／QC scope 過濾，只輸出標準化欄位與來源欄位，不輸出 `raw_payload`、token 或 secret；前端品質分析頁的下載按鈕直接呼叫 API。

## 實作範圍

- `GET /api/v1/observations/export.csv`
- 預設 `qc_status=PASS`，可明確指定 `PASS`、`REVIEW` 或 `REJECT`。
- 支援 `farm_id`、`variable_code` 篩選，project scope 由 authenticated principal 決定。
- CSV 保留 observation id、scope、變項、值、單位、時間、QC、source、mapping 與 calibration 欄位；不含 raw payload。
- 回應與前台訊息維持研究結果不可發布；資料匯出不代表風險預測或管理建議已核准。

## 驗收結果

- P27 targeted backend：4 passed，2 warnings，1.11s。
- 全量 backend regression：207 passed，26 warnings，78.58s。
- frontend unit：5 passed；production build 成功（Vite 6.4.6）。
- GitHub Actions：建立 PR 後執行。

## 放行判定

只有 CSV schema、QC 過濾、project scope、敏感欄位排除與前端建置均通過時，P27 才視為完成；不解除科研 release gate。
