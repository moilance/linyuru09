# 智慧養殖完整 Python 研究工作包｜生物統計 × 演變模型 × 機器學習

本包直接取回完整研究母稿所附 Aim 1–3 原始驗收包、13份實驗 SOP／QC 表單及既有研究程式。新增 `integrated.py` 將原 Aim 1 的實際 `load/validate/freeze/derive/primary/contrast` 呼叫串入新研究流程：原始量測 → 個體 → 獨立缸 → 分時點區組效果 → 獨立批次核對 → 事前可得的場域暴露歷史 → 演變特徵 → 固定模型家族比較 → 離線政策評估。**不是把三套示範的分數湊成一套成功案例。**

## 1. 在 M5 Pro／64 GB 執行

使用原生 arm64 Python；Python 3.13 為此次 Linux 測試版本。以終端機進入解壓縮目錄，先確認 `uname -m` 及 `python3 -c "import platform; print(platform.machine())"` 皆為 arm64。若無對應 wheel，停止並讓 Codex 提出版本調整及重測，不用 Rosetta 或強制編譯作替代。下列指令可直接使用，環境僅需 CPU：

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-tested.txt
python -m pip check
export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 VECLIB_MAXIMUM_THREADS=4 MKL_NUM_THREADS=4 NUMEXPR_NUM_THREADS=4
python -m pytest -q test_integrated.py
python integrated.py demo --out mac_linked_demo
python verify_outputs.py mac_linked_demo/results
```

`python run_all.py --out mac_full_acceptance` 依序執行三個舊模組測試及新模組測試、整合示範與機率回算。若需原版三套完整示範，另加 `--with-legacy-demos`；Aim 1 的蒙地卡羅工作可能較久。一次只跑一個分析，24 GB 為程序軟性規劃預算，不是硬性限額。先確認磁碟及實際記憶體壓力。輸出必須新建目錄；不要覆寫本包內證據。Mac 實測結果請另保存 `sw_vers`、架構、Python、`pip freeze`、測試與報告。不要對照 Linux 執行秒數作 Mac 效能保證。

## 2. 研究模組及檔案

- `legacy/aim1/`：實驗資料契約、個體／缸彙整、區組模型、限制置換、Holm、TOST、MNase nAUC、候選區域、血球功能分解、功效模擬、MixedLM診斷、圖表。原版 `workflow.py` 的真實研究草稿核准程序保留；原始FCS、定序及LC-MS流程仍由專業軟體／共儀完成。
- `legacy/aim2/`：原三層模型、分組驗證、Elastic Net、Random Forest、時間資料資格與原版結果。
- `legacy/aim3/`：原截距校正、拒判及政策評估、成本／資源／部分碳排情境公式。非真實部署。
- `legacy/sop/`：13份人工方法與品質模板及舊契約。人工核准不由模型取代。
- `integrated.py`：新共同工作流，L2固定家族為主要資訊增量比較；原 A/B/C 不依賴演變模型，新 A-E/B-E/C-E 加入由真實生物統計運算得到的候選演變特徵。樣本、時窗、分組、預處理及評估一致；另有各可用群，不跨群直接相減分數。
- `verify_outputs.py`：核對輸出雜湊、SQLite完整性、特徵與結局分離、係數回算所有持出預測機率及演變模型雜湊。
- `demo/`：此次實際執行之完整合成輸入、輸出及本機驗收紀錄；所有數據為虛構。舊測試記錄獨立保存，不將其與新測試混稱為一次正式驗收。
- `templates/`、`docs/`：真實研究收件欄位、方法對照、統計分析計畫（SAP）、研究資料庫規格、核准模板及作業順序；不是已取得真實資料或正式 SOP 參數。

## 3. 真實研究如何開始（目前未以實際資料驗收）

由研究主持人先鎖定方法、事件定義、資料權利、物理獨立性、檢定力與QC，依原 Aim 1 契約分別準備實驗開發與獨立驗證兩個 Study。新 `templates/` 是欄位規格。所有 `protocol_real_template.json` 的待填參數須有實測或審核依據；不能直接把合成值當正式門檻。依 `docs/DATA_CONTRACT.md` 準備實際小型研究資料後，先執行：

```sh
python integrated.py freeze --data /path/to/approved_study --out /path/to/input_manifest.json
python integrated.py run --data /path/to/approved_study --approval /path/to/pi_approval.json --out /path/to/new_analysis_draft
python verify_outputs.py /path/to/new_analysis_draft
```

真實分支只產生 **LOCAL_RESEARCH_DRAFT**；不承諾已獨立驗證，也不儲存可供養殖管理部署的模型。必須由研究者核對來源、SOP、事件標籤、切分、場域相容性及結果。若沒有事前演變模型版本、場域橋接證據與核准時間，E 特徵一律不啟用；原 A/B/C 可在合格場域資料下獨立分析。原始室內資料結構失效會停止整合流程，此時可獨立執行原 Aim 1 或 Aim 2 模組並保留失敗證據。真實資料不應放入外部AI工具或上傳到雲端；原列管資料、權限及機密不得帶入。SHA-256只證明檔案完整性，不證明科學正確性、資料真實性、合法權利或電子簽章。

## 4. 計算與主張的邊界

新流程目前只實作代表性鹽度暴露與已恢復、可比的固定小時視窗；不是所有時間、物種或養殖系統的通用數位孿生，也不直接分析疾病病原。場域影像、聲學及氣象預報原始檔、其他連續感測及管理資料須由合格的收件與前處理流程對應，尚未接通自動 API。既有全體學及進階模型仍為條件式研究，不宣稱已實作原始組學比對或大規模 WGBS 推論。新增 E 特徵為「室內同時間相對對照的吞噬功能效果估計（百分點）」；**不是養殖池當下的實測吞噬值、不是將p值輸入AI、不是用合成資料替代真實生物學，也不是因果疾病模型**。效果方向與預測增益可以是負向結果；資料不足或超出匹配條件不填補、保留拒判。真實前瞻警示時間、校正、政策安全及成本需另依 Aim 3 獨立驗證；本包離線政策回放不產生真實警示與管理操作。
