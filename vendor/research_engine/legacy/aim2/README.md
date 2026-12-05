# Aim 2｜白蝦智慧養殖預測研究的本機合成驗收包

**用途：** 科研流程驗收及資料契約設計，不是已訓練完成的真實白蝦模型、現場決策系統或部署套件。所有合成樣本、場域、事件、特徵與數值均為虛構；產出的模型分數不能作為生物學研究成果。不得輸入原團隊列管資料。Aim 1 和 Aim 3 依完整研究計畫及原實驗資料契約繼續執行。本包不改動 AquaOmics。

## M5 Pro／64 GB 操作

1. 解壓縮後使用 Codex 開啟本資料夾，先閱讀 AGENTS.md、SAP.md、DATA_CONTRACT.md。本次只跑合成測試，不要求架設資料庫、網站或GPU環境。
2. 安裝原生 ARM64 的 Python 3.13（測試環境為 Python 3.13.5）；在終端執行 `uname -m`、`python3 -c "import platform; print(platform.machine())"`，Mac 應為 arm64。若不是，停止並檢查原生 Python。版本以實機相容性為準。
3. 執行 `python3 -m venv .venv`，再 `source .venv/bin/activate`。執行 `python -m pip install -r requirements-tested.txt`。這是 Linux 實測套件版本清單而非完整跨平台雜湊鎖定；如果 macOS ARM64 某一版本無 wheel，先記錄不相容原因，不強迫原始碼編譯或 Rosetta。經核准調整版本後必須全數重測。
4. `export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 VECLIB_MAXIMUM_THREADS=4 MKL_NUM_THREADS=4 NUMEXPR_NUM_THREADS=4`。
5. `python -m pytest -q`。現有 30 項測試已在 Linux 通過；實機結果未驗證。不要移除失敗測試或放寬科研規則。
6. `python aim2_demo.py --output mac_demo_results`。只生成合成資料，無真實檔案讀取；不會存可供部署的模型。比較既有 `demo_results/report.json` 的計數、輸入雜湊（跨平台浮點 CSV 可能有差異，需檢查）、資料分割、預測結果及版本。不得要求不同平台浮點值位元一致；先檢查可解釋差異及容忍範圍。
7. `python -m pip freeze > mac_environment.txt`，保留終端輸出及 report。macOS `resource.getrusage` 回報 RSS 位元組，Linux 回報 KiB，本程式已換算。一次只執行一個分析，CPU 優先，24 GB 為程序軟性預算，超出或記憶體壓力升高由研究者停止；程式未實作硬體資源硬上限。

## 檔案

- `aim2_demo.py`：自動生成虛構風險窗及已摘要的特徵；以 time-as-of 條件核對、切分、分組調參及模型比較。另有獨立 `salinity_window` 小型示範，非完整感測資料 ETL。
- `test_aim2.py`：30 項合成及錯誤情境測試。`tests.txt` 為本次 Linux 實際輸出。
- `demo_results/`：合成資料、特徵資格、共同群、A/B/C模型及固定L2敏感度、覆蓋率與報告。合成資料共8場、60池次週期、1080個排程窗。`metrics.csv` 的 AP 是 average precision，而不是梯形 AUPRC。`paired_deltas.csv` 為候選組合配對點估計；固定L2比較可由 metrics.csv 同群數值相減。沒有正式群集信賴區間。
- `templates/`：供人工整理真實研究的空白欄位表；未自動匯入、沒有現場資料；不可直接餵入合成程式。
- `SAP.md`、`DATA_CONTRACT.md`：科研資格與正式研究仍需核定的分析規則。
- `aim1_reference/`：前版原始 SOP 與 QC 人工紀錄包（原樣保存）。

## 重要限制

合成事件發生率與特徵相關由生成器指定，非真實生理效應。新場只兩家，沒有足夠群集推論。預報示範 `rain_prob` 是虛構的48小時機率，不代表 CWA 鄉鎮產品的實際欄位或可將分時段降雨機率相加。`route` 只描述資料可用層及已知活動事件；不是已驗證的降階預測政策。未實作真實 CWA API、XGBoost、完整原始時序處理、正式校正更新、場域 OOD 判定、成本效益、警示與介入。正式研究須由 PI 鎖定事件定義、資料年齡、時窗、缺值與樣本數，實際資料採合法授權另開研究流程。不得使用任何合成輸出部署養殖決策。
