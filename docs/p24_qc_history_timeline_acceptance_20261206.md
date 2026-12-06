# P24 QC History Timeline 驗收紀錄

日期：2026-12-06（Asia/Taipei）

## 目的

把 P23 的 QC 一次性決策延伸成可讀的 project-scoped 追溯鏈。使用者可以查看單一批次的 `IMPORT_PREFLIGHTED`、`IMPORT_SUBMITTED` 與 `QC_REVIEW_DECIDED` 事件，確認目前狀態如何形成；前端不自行拼接或硬編碼事件。

## 實作範圍

- `GET /api/v1/imports/{import_id}/qc-history`
- `read` capability 可讀取，跨 project 回傳 404。
- 只返回指定 import batch 的三類收件／QC 事件，依建立時間與事件 ID 正序排列。
- React 品質管理的批次詳細頁顯示 API-backed QC history timeline。
- 回應持續標示 `SYNTHETIC_ONLY` 對應的鎖定發布欄位：`LOCKED`、`scientific_release=false`、`prediction_release=false`。

## 驗收結果

- P24 targeted backend：5 passed，2 warnings，1.00s。
- 全量 backend regression：201 passed，26 warnings，81.05s。
- frontend unit：5 passed；production build 成功（Vite 6.4.6）。
- GitHub Actions：建立 PR 後執行。

## 放行判定

P24 只增加資料品質歷程可觀測性，不改變 QC 決策、科研引擎、模型結果或發布閘門；未通過 project scope、事件排序與前端建置驗證前不視為完成。
