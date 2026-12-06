# P19 研究工作生命週期可視化驗收證據

- 驗收日期：2026-12-06（Asia/Taipei）
- 基線：P18 PR #20 已合併至 `main`
- 範圍：job-scoped lifecycle API、React 研究頁時間線、project scope 與 read capability 隔離
- 資料狀態：合成資料與虛構研究工作；`SYNTHETIC_ONLY=true`
- 發布狀態：`scientific_release=false`、`prediction_release=false`、`release_state=LOCKED`

## P19 實作

1. 新增 `GET /api/v1/analysis-jobs/{job_id}/lifecycle`，只回傳目前 project scope 的該 job audit lineage。
2. 將 P18 dispatch、worker、watchdog 狀態映射為 QUEUED／RUNNING／SUCCEEDED／FAILED，保留 actor、時間、理由與事件雜湊。
3. React 研究工作頁新增唯讀生命週期時間線；不建立任何發布 mutation，也不在前端計算科研結果。
4. 新增 viewer read access、跨 project 404 與 event ordering 測試；Chromium worker E2E 驗證成功工作顯示 RUNNING／SUCCEEDED。

## 驗收結果

待執行本機測試與 GitHub Actions CI；未完成前不視為 P19 通過。

P19 不改變原始科研引擎、研究假說、資料契約、PI 放行條件或 P7 release gate。
