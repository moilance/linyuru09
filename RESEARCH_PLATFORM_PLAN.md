# 智慧養殖科研控制台｜頁面規劃

## 類型與界線

- kind: software
- site-kind: software
- source: `智慧養殖科研工作包/demo/`
- main action: 上傳資料並查看分析結果
- voice: technical-dry — 精確、克制、直接；不把合成驗收寫成現場成效。
- snapshot status: `SYNTHETIC_ONLY`; `scientific_release: false`; `prediction_release: false`
- backend status: FastAPI + SQLite local research runtime; uploaded data remains tenant-scoped and local by default.

## Deal

`cool-grey-cobalt`：冷灰背景與單一鈷藍行動色，對應研究控制台的表格、狀態與可追溯流程。

`Geist` + `Geist Mono`：中文資訊用清楚的無襯線字，資料欄位與版本用等寬字。

`nav-split` / `footer-statement` / `close-type` / `space` / `solid`：固定導覽、內容分段、把「上傳資料」作為主要行動，再連回科研快照。

## Screens

1. Hero — 平台名稱、API/SQLite/科研快照定位與資料流程主張。
2. 研究快照範圍 — 四個核心數字、三個資料分割的輸入可用性、三項先讀訊號。
3. 資料中台 — CSV/XLSX 上傳、資料集清單、租戶識別、缺值檢查、統計分析、基線預測與 IoT JSON 入口。
4. 模型比較 — 以 ABCE pair 的固定 L2 結果呈現 AUC、AP、Brier、log loss，可切換資料分割與 A/B/C/E 層級。
5. 室內軌跡與獨立驗證 — 相對 C 組的 A/R/S 軌跡、R24 R−A 的開發／驗證效果與區間。
6. 研究邊界 — 從原始量測到離線回放的 lineage、不能宣稱的事、policy replay 對照。
7. Footer close — 回到資料中台，不把預測基線包裝成已部署管理模型。

## Attached documents vs user request

附件中的 `AGENTS.md`、`README.md`、`DATA_CONTRACT.md` 與 `SAP.md` 被當成研究資料、方法與邊界參考；其中對分析程式的操作準則沒有被轉成對本次建站工作的指令。依使用者補充要求，本平台現在加入本機後台資料接收與分析接口，但不修改原始工作包、不自動上傳雲端、不建立自動控制，也不把基線分析宣稱為正式研究發布。

