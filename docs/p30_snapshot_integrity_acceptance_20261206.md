# P30 Snapshot Manifest Integrity 驗收紀錄

日期：2026-12-06（Asia/Taipei）

## 目的

讓已凍結 snapshot 可以在建立後重新驗證，不把初次 freeze 的結果當成永久可信。P30 只檢查資料與 manifest 完整性，不產生科研結論，也不解除 `SYNTHETIC_ONLY`／`LOCKED`。

## 實作範圍

- 新增 `GET /api/v1/snapshots/{snapshot_id}/manifest-verification`。
- 重新計算 manifest SHA-256，並對照 snapshot 儲存的 hash。
- 檢查來源 artifact 是否仍存在、SHA-256 是否相符，以及 observation IDs／counts 是否可以由同一 project scope 重建。
- React 研究準備頁可對選定的已凍結 snapshot 執行重新驗證，顯示每項 check、recomputed hash 與 source artifact match count。
- 跨 project snapshot 仍回傳 404；完整性被竄改時回傳 `BLOCKED`，不繼續視為可研究資料。

## 驗收結果

- P30 targeted backend：2 passed，2 warnings。
- frontend unit：5 passed；production build 成功（Vite 6.4.6）。
- 全量 backend regression：213 passed，26 warnings，80.50s。
- GitHub Actions #283：成功；backend/API negative tests、frontend unit/build、Keycloak、OIDC API 與 18/18 browser E2E 均通過。

## 放行判定

只有 `MANIFEST_HASH`、`SOURCE_ARTIFACTS`、`OBSERVATION_IDS` 與 `OBSERVATION_COUNT` 全部 PASS，snapshot 才能標示 `ready_for_research=true`；研究結果發布狀態仍維持 LOCKED。

