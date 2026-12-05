# 白蝦 Aim 1｜本機科研統計與資料契約驗收包

**唯一主要比較：R24 的 R−A 吞噬比例差（百分點）。** M1 先導規劃為三批、四組、各組每批三個獨立缸、五時點、每缸時點兩尾破壞性取樣。所有內附觀測均為合成資料，無真實白蝦研究結果；不需要 AquaOmics、伺服器、雲端、GPU 或新演算法。本包是獨立 Python 核心分析參考實作，不是完整實驗室資訊系統或正式科研放行證明。

## 1. 在 M5 Pro（64 GB）進行第一次實機驗收
解壓至自己可控的本機科研資料夾，Codex 先讀 `AGENTS.md`、`SAP.md` 與 `DATA_CONTRACT.md`。不要放入原團隊列管、未授權或可識別養殖戶資料。原生終端操作：

```bash
uname -m
# 預期 arm64；先確認已安裝原生 Python 3.12 或 3.13，勿修改系統 Python。
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --only-binary=:all: -r requirements-core.txt
python -m pip check
python workflow.py env --require-mac-arm64 --out mac_environment.json
python -m pytest -q test_workflow.py
python workflow.py validate --data synthetic_data
python workflow.py freeze --data synthetic_data --out mac_freeze.json
python workflow.py run --data synthetic_data --out mac_run_01
python -m pip freeze > requirements-macos-arm64.lock.txt
```

若使用 3.13，將 `python3.12` 換成已確認原生的 `python3.13`。核心環境與 Linux 測試版本未必相同，不把 Linux 版本表當作 Mac 鎖檔；無 wheel 或 import 失敗即停，先由 Codex 查核相容性。`mac_run_01` 必須是不存在的新目錄，重跑換新名稱，不覆寫。`--skip-power` 可用於快速核心分析回歸；正式設計敏感度另跑。所有程式均在本機運行，套件安裝需要可用網路。不得用真實資料向外部服務提問。

**實際資源驗收**：啟動時環境報告記錄原生架構、Python、套件、RAM、可用記憶體、swap、剩餘磁碟及 BLAS 執行緒；執行內以 threadpoolctl 限制支援的 native pools 為 4，非整台電腦 CPU 硬限制。完成時記錄程序自身 RSS 峰值、耗時及 swap；以活動監視器人工觀察系統記憶體壓力、其他程序及磁碟（規劃至少 100 GB，且足夠備份/暫存）。24 GB RSS 是軟性預算而非強制記憶體限制。先只執行一項分析。長時間黃／紅壓力、swap 不斷增加、未通過 4 threads 檢查或 RSS 超預算時先停。不得為速度減少獨立缸。

### 期待的合成驗收結果
- 360 個計畫／已採個體、36 缸次、5,976 筆量測列（包括技術重複）；主要比較為 18 缸、14 殘差自由度、8,000 種條件式分派。
- R−A 約 −8.5416667 百分點、模型 95% CI 約 [−13.0612760, −4.0220573]、exact p=0.002；跨版本允許合理浮點誤差，不以 PNG/PDF 位元相同作統計標準。
- 血球組成 + 亞群內功能兩部分須等於總差；每尾技術重複先摘要、每缸兩尾等權；不得把 5,976 列當作 n。
- MixedLM 在已測 Linux 環境出現邊界警告，保留 `STOP_DIAGNOSTIC`，不發布係數；`time_contrasts.csv` 是事前指定的分時點描述估計，未校正 p 不作確認性主張。不同平台若無警告亦須人工審查診斷。
- 18 個模擬情境各 1,000 次（含零效應與缺失、變異、個體數、區組及時間相關敏感度），全為假設值。`power_simulation.csv` 記錄條件與無條件拒絕率、停止、區間涵蓋、MC 區間及真實模擬邊際效應。

## 2. 目錄及檔案用途

- `workflow.py`：合成產生、驗證、凍結、分析、檢定力、報告及圖表。`test_workflow.py`：正向與反向資料資格測試。
- `synthetic_data/`：具完整欄位與來源說明的合成資料；不得改名為真實資料。`demo_results/`：實際運行產出、雜湊、向量 PDF 與 300 dpi PNG、試驗資格紀錄。`tests.txt`：Linux 測試記錄；`requirements-linux-tested.txt` 為直接依賴實測版本記錄，非完整 Mac 鎖檔。
- `templates/`：六張核心 CSV 空白模板、欄位字典、feature 註冊表、研究設定與人工核准模板；另提供需人工審核的原始暴露、儀器 QC、SOP、樣本保存、預測放行模板。支援模板不代表已實作該儀器原始檔解析或 AquaOmics 介接。
- `legacy/`：上一版原始啟動包封存，勿與新資料格式混合或納入新測試計數。

## 3. 真實資料路徑（仍須新 Study 人工驗收）

先以現有空白模板建立一個獨立受控資料目錄。`study_template.json` 的所有待確認值必須依正式 SAP、先導 QC、倫理、權利與隨機化紀錄填寫。核心 CSV 僅接收**已由研究者審核的下游數值**，不是流式 FCS、原始 Western blot、MNase 影像、LC-MS 或 WGBS 分析器；原始檔應依來源表於受控路徑保存並用 SHA-256 核對。實際方法、儀器門檻、分母定義、參考區域和允收窗須由 PI 審核，不得採用 `DEMO_` 或合成門檻。只有完成真實資料、實機、盲化 QC、正確分派及方法的人工審核，才可使用核准 JSON 紀錄授權草稿分析。

```bash
python workflow.py validate --data local_study
python workflow.py freeze --data local_study --out local_freeze.json
# PI 審閱 local_freeze.json 與 SAP、原始 QC、授權；複製 approval_template.json 至獨立本機目錄後填寫。
python workflow.py run --data local_study --approval pi_review.json --out local_draft_01 --skip-power
```

核准 JSON 是本機稽核紀錄，不是電子簽章、權限控制或法律授權。真實分析輸出一律標示 `LOCAL_RESEARCH_DRAFT_PI_REVIEW_REQUIRED`，`scientific_release=false` 及 `prediction_release=false`；必須另由 PI 核對資料與結果。已試驗的是合成流程及錯誤攔截，未有真實白蝦資料、尚未驗收真實分析路徑或不同的分派。對不同的取樣時程、共享水迴路、混樣、未平衡設計或不同組織的體學資料，應由 PI 修訂 SAP、重寫契約並另行測試，不要把資料改成程式想看的形式。

## 4. 檢定力個別情境

```bash
python workflow.py power --config templates/power_scenario.json --out new_power.json
```

更改假設前應先讀 `SAP.md`，以先導估計與生物學最小重要差異制定情境，不能利用合成結果選擇實際暴露條件或證明正式樣本數足夠。

## 5. 進入 AquaOmics 的界線

本包只產出 CSV、JSON、圖件及雜湊；不呼叫 AquaOmics API、不寫 PostgreSQL、不建立新 UI、不安裝 AI／GPU 套件。正式介接需獨立真實 Study 通過人工審核後才設計唯讀匯入，必須保留 `data_kind`、方法、來源、採樣和可得時間、QC、統計資格、實驗單位、研究用途及版本。跨批次及場域驗證另作 Aim 2；即使統計有差異，也不得自動成為預測特徵。
