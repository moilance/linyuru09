# Aim 3｜本機科研決策分析驗收包

本包是獨立的 **SYNTHETIC_ONLY** 科研方法示範，與 Aim 1、2 合成資料分開生成。不包含可部署模型、真實養殖場資料、CWA API、AquaOmics 介接或介入指令。所有數值、場域及成本都是虛構情境；不得作為養殖安全線、效益承諾、正式收案規模或實際資料品質證據。

## M5 Pro（64 GB）本機驗收
先用既有 Aim 1/2 的原生 arm64 Python 環境，如需新環境，依實機可用 wheel 選擇受支援的 Python 3.12 或 3.13。不要安裝 PyTorch、GPU、資料庫或容器。CPU 4 threads，單工作優先，沿用 24 GB 程序軟性預算。先檢查 `uname -m`、`python -c "import platform; print(platform.machine(), platform.python_version())"`（期望 arm64），再執行：

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-tested.txt
python -m pip check
python -m pytest -q
python aim3_demo.py --out local_demo
```

requirements-tested.txt 是目前 Linux Python 3.13 的實測版本；並非已核驗 Mac 相容性的鎖檔。若無相容 wheel，先記錄錯誤，再採有依據的版本調整並跑全部回歸測試。macOS 的 `ru_maxrss` 單位與 Linux 不同，程式已分支換算。實機另存 `sw_vers`、`uname -m`、`sysctl -n hw.memsize`、`pip freeze`、測試輸出、執行時間及峰值 RSS。實機結果不要覆蓋原 Linux 證據。

## 實作範圍
- 新生成 4 個虛構場、8 口池、各 40 個 48h 非重疊窗，共 320 窗；前 20 窗為校正、後 20 窗為封存測試。合成機率直接依生成器設計，不是 Aim 2 真實或既有合成模型的重訓結果。
- 按場／資料層使用較早、已核驗且合格結局做截距校正，示範門檻至少20窗且至少5事件及5非事件；門檻僅軟體測試，非正式樣本數或可用性標準。資料不足保留虛構共同模型。實際新場共同模型未驗證、支撐域或權利不合格時，不可直接套用。
- 當下資料資格、已核准層級與期限決定 C/B/A 或拒判；不讀未來結局。C>B>A 僅是合成政策測試，不預設真實 C 最佳。所有層級批准是假設值；0.30 閾值與60分鐘回報期限皆為示範。真正的政策須由開發資料、作業能力與成本鎖定，並獨立驗證各路徑。
- 窗級警示與已核驗事件相配；同一事件唯一、非重疊。無追蹤不算陰性；拒判事件列入未提前警示；警示時間晚於事件發生不得算成功。未實作重疊視窗警示合併、真正 OOD 檢測、校準斜率更新、群集 CI、正式事件收案或干預效益。
- 成本及碳排：純情境公式與單位驗算；沒有推算真實避免損失。IPCC AR6 100年 GWP 非化石 CH4=27、N2O=273；電力係數0.5 kgCO2e/kWh為假設，不是台灣現行公告值。示範只計池面氣體交換及電力，不是完整生命週期或碳匯。

## 目錄
`aim3_demo.py`、`test_aim3.py`、`SAP.md`、`DATA_CONTRACT.md`、`templates/` 為核心。`demo_results/` 是實際合成執行輸出；`tests.txt`、`demo_stdout.txt` 為 Linux 紀錄。圖46由示範輸出重建；圖47、48為情境／邊界設計，完整圖件另附於圖件 ZIP。`references/` 中保留前版 Aim 2 及 Aim 1 驗收包、SOP 表單的原始壓縮檔（不重新核驗）。
