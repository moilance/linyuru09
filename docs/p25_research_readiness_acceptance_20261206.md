# P25 Research Readiness 驗收紀錄

日期：2026-12-06（Asia/Taipei）

## 目的

在資料進入 FROZEN snapshot 與背景研究工作前，提供一個由資料庫狀態推導的 readiness preflight。平台明確列出可用 `QC_PASS` 批次、待提交、待人工 QC 與沒有合格資料等阻擋原因；不以前端靜態數字代替資料判定。

## 實作範圍

- `GET /api/v1/research-readiness`
- 依目前 project／farm scope 統計 `PREFLIGHTED`、`QC_REVIEW`、`QC_PASS`、`QC_REJECT`。
- 返回 `eligible_import_ids`、結構化 `blocked_reasons` 與 `ready_for_snapshot`。
- React 研究準備頁顯示 API-backed readiness banner 與阻擋原因。
- readiness 只檢查研究資料準備，不繞過 snapshot freeze、研究 worker verifier 或 P7 release gate。
- 回應維持 `LOCKED`、`scientific_release=false`、`prediction_release=false`。

## 驗收結果

- P25 targeted backend：4 passed，2 warnings，0.78s。
- 全量 backend regression：203 passed，26 warnings，79.18s。
- frontend unit：5 passed；production build 成功（Vite 6.4.6）。
- GitHub Actions：建立 PR 後執行。

## 放行判定

只有 readiness 計算、project scope、前端 API 接線與全量 regression 均通過時，P25 才視為完成。此階段不發布任何科研結果或風險預測。
