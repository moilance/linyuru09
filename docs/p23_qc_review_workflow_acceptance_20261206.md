# P23 QC Review Workflow 驗收紀錄

日期：2026-12-06（Asia/Taipei）

## 目的

將 `QC_REVIEW` 批次接到真正的 project-scoped 人工 QC 決策流程。`qc_reviewer`、`pi` 與 `system_admin` 可提交一次性 `PASS`／`REJECT`，理由、角色、時間與前後狀態會寫入批次 JSON 與 hash-linked audit event。此流程只管理資料品質，不代表科研結果通過發布閘門。

## 實作範圍

- `POST /api/v1/imports/{import_id}/qc-review`
- `decision` 僅接受 `PASS` 或 `REJECT`；理由至少 10 字。
- 僅具備 `qc` capability 的角色可寫入。
- 資源必須屬於目前 project scope，跨 project 回傳 404。
- 非 `QC_REVIEW` 或已有決策的批次回傳 409，不允許覆寫。
- `QC_PASS`、`QC_REJECT`、`QC_REVIEW_DECIDED` audit event 完成同一交易提交。
- React 品質管理頁只在 `QC_REVIEW` 批次顯示 API-backed 決策操作。
- 回應持續標示 `SYNTHETIC_ONLY`／`LOCKED`，不產生或發布科研結論。

## 驗收結果

本機驗收結果如下，並由 CI runner 再次執行同一套測試：

- P23 + P22 + P21 targeted backend：7 passed，2 warnings，1.08s。
- 全量 backend regression：199 passed，26 warnings，81.48s。
- frontend unit：5 passed；production build 成功（Vite 6.4.6）。
- GitHub Actions：建立 PR 後執行。

## 放行判定

P23 只在 QC workflow 的權限、project scope、一次性決策、理由驗證、audit integrity 與前端建置均通過時視為完成。科研結果仍不可直接發布，正式資料、正式 IdP、正式 Secret Manager 與雲端部署不在本次驗收範圍。
