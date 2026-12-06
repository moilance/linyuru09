# P29 Dataset Selection / Snapshot Manifest 驗收紀錄

日期：2026-12-06（Asia/Taipei）

## 目的

補強研究資料集選取、snapshot manifest 驗證與前台可追溯證據。P29 不產生新的科研結論；所有資料與研究輸出仍標示 `SYNTHETIC_ONLY`，發布狀態維持 `LOCKED`。

## 實作範圍

- 新增 `POST /api/v1/snapshots/selection-preview`，在不寫入 snapshot 的情況下驗證選取批次。
- 驗證 project／farm scope、批次 `QC_PASS`、獨立核准者、normalized observation 筆數及每個原始 artifact 的 SHA-256。
- 產生 `p29-snapshot-manifest-v1`、來源 artifact index、observation IDs、QC 狀態計數與 deterministic manifest hash。
- `/api/v1/snapshots/freeze` 使用相同 helper 再驗證一次，並把選取 manifest hash 保存在 immutable snapshot manifest。
- React 研究準備頁新增資料集驗證按鈕、逐項 check 結果、manifest SHA-256、來源檔案與 hash 摘要；唯讀角色可查看證據但不能 freeze。

## 驗收結果

- P29 targeted backend：4 passed，2 warnings。
- frontend unit：5 passed；production build 成功（Vite 6.4.6）。
- 全量 backend regression：211 passed，26 warnings，83.16s。
- GitHub Actions #274：成功；backend/API negative tests、frontend unit/build、Keycloak、OIDC API 與 18/18 browser E2E 均通過。

## 負向驗收

- `QC_REVIEW`／非 `QC_PASS` 批次會回傳 `ready_for_freeze=false` 並列出 `QC_PASS_ONLY` 阻擋項。
- 跨 project 批次回傳 404，不洩漏其他 project 的 manifest 或來源資訊。
- 同一使用者建立的批次維持原契約 403，不可自行凍結。

## 放行判定

只有選取資料集完成 scope、QC、獨立核准、觀測筆數與來源雜湊驗證，且前台呈現可追溯 manifest 證據時，才允許進入 snapshot freeze；P29 不解除科研結果發布鎖。

