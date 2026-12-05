# P0 研究架構與環境盤點（2026-12-05）

## 文件角色與請求邊界

使用者本次請求是「建立獨立平台雛形，先完成 P0、再完成可運行的 P1 收件平台」。附件中的 `AGENTS.md`、完整開發主提示詞、研究計畫書、`research_registry.json` 與 `驗收矩陣.csv` 是規格、限制、研究方法與驗收條件，不是取代使用者請求的聊天指令。原科研工作包內的 `AGENTS.md` 則是其唯讀保護規則；本平台以外部 adapter 介接，不改寫其程式或研究假說。

## 已讀取與保留

- 最新研究計畫：`reference/20261205/氣候韌性與生物學導向智慧養殖_完整研究計畫書_科研平台與雙軌資料整合版.docx`（888 段落、131 表格、1,020 個 body children；已以 python-docx 逐段／逐表讀取，並渲染為 172 頁檢查首頁、中段方法頁與參考文獻頁；LibreOffice 渲染環境缺少部分中文字型，方框字是渲染器限制，不改寫原文件）。
- 主提示詞、`AGENTS.md`、開始使用文件、IoT 合成訊息、研究 registry、驗收矩陣均保留在 `reference/20261205/`。
- 原 Python 工作包完整唯讀副本：`vendor/research_engine/`（225 個檔案）；原始 zip：`vendor/research_engine_original.zip`。

## 研究與工程架構

1. 真實養殖紀錄／氣候水文／設備／受控實驗 → 原始保存與共同契約。
2. QC、時間／單位／來源／權利與快照凍結 → 合格資料才能進科研流程。
3. 原工作包：Aim 1 生物統計（C/A/R/S、T0/E48/R6/R24/R72、R24 R−A），Aim 2 48 小時新健康事件之 A/B/C 固定模型家族與具資格時的 E，Aim 3 靜默前瞻與成本／資源評估。
4. P1 只建立資料收件、觀測正規化、Plotly 時間序列、權限／追溯與耐久 job 邊界；不產生正式科研結論、風險機率、管理警示或自動控制。
5. P2 worker 預留 allow-listed adapter。Celery／RabbitMQ 與 APScheduler 尚未接通，HTTP request 不執行研究程式。

## 原始程式與套件盤點

| 模組 | 重要入口／內容 | 保護狀態 |
| --- | --- | --- |
| integrated | `integrated.py fixture/demo/freeze/run`；`verify_outputs.py`；`run_all.py` | 唯讀副本，P2 adapter |
| Aim 1 | `legacy/aim1/workflow.py`、38 項測試與統計／QC | 不變更 |
| Aim 2 | `legacy/aim2/aim2_demo.py`、時間資格、分組驗證、A/B/C/E | 不變更 |
| Aim 3 | `legacy/aim3/aim3_demo.py`、校正／拒判／政策回放 | 不變更 |
| P1 API | FastAPI、Pydantic、Pandas、NumPy、Plotly、SQLAlchemy、Alembic | 新增於 `backend/p1/` |
| P1 UI | React、TypeScript、SCSS、Vite、react-plotly.js | 新增於 `frontend/` |

研究工作包原 requirements（NumPy、Pandas、SciPy、statsmodels、scikit-learn、matplotlib、psutil、pytest、threadpoolctl）仍由原副本保存；P1 另列 `requirements-p1.txt`。未將原研究依賴重寫成平台依賴，以免破壞既有驗收。

## 資料契約盤點

IoT／人工資料共同事件欄位：`device_id`、`event_id`、`sequence_no`、`observed_at`、`measurements[{channel_id, variable_code, value, unit}]`、`firmware_version`。伺服器補上 project/farm/pond/cycle、`received_at`、`available_at`、`qc_status`、`source_id`、`calibration_version`。原始時間保留、計算時間轉 UTC；缺值保留並標記，不補零；`device_id + event_id + channel_id` 是重送／衝突判定鍵。

人工匯入支援 CSV／無巨集 XLSX；保留原始 bytes、檔名、大小、SHA-256、接收者、mapping 版本與 source row。未驗證公式、巨集、未知單位、缺時區、壞檔、路徑穿越及超限檔案拒收或標記 QC；原始來源不覆寫。

## 環境與資料庫

- 目標資料庫：PostgreSQL 16；啟動材料為 `.env.example` 與 `docker-compose.p1.yml`。
- 本機無 PostgreSQL 時，P1 測試可指定 `sqlite:///...` fallback；這不是 PostgreSQL 的通過聲明。
- Mac arm64、原生 Python、CPU-first、單一重型 worker、24 GB RSS 軟性預算及 100 GB 磁碟參考，均由研究計畫與主提示詞保留為待測環境條件。
- Migration：`alembic/versions/0001_p1_intake.py`；ORM schema：`backend/p1/db.py`。

本次開發環境實測：`uname -m=arm64`、macOS 27.0、Python 3.9.6 arm64、Node v22.23.2、npm 10.9.8；本機沒有 `docker` 與 `psql` executable，因此 PostgreSQL daemon／Docker compose 尚未實機驗收。工作區約 787 MB，其中唯讀研究引擎副本約 43 MB、前端含 node_modules 約 326 MB。

## 驗收矩陣對應（P0／P1範圍）

- AC-015–028：P1 人工／IoT 雙軌、時間／單位、重送／衝突、公式／巨集、快照與資料資格。
- AC-037–042：P1 project／farm scope、角色權限、禁止自行凍結、參數化查詢、原始檔案安全。
- AC-045–052：P1 API/UI 唯一路由、實際按鈕、雙語標示、Plotly 來源與無資料狀態；正式研究報告下載仍待 P2/P3。
- AC-053–055：目前只提供環境與測試入口，Mac arm64／PostgreSQL 實機／資源壓力／完整矩陣尚未宣稱通過。

## 雜湊證據

```text
vendor/research_engine_original.zip
2005670a2aae2f20beddca898d0eb8e40092743610dc183179c2c2310182a020
reference/20261205/research_registry.json
f7c107d3fc0af4c945458a19352428336a9335568739a0fc8376cfa6b6737315
reference/20261205/驗收矩陣.csv
79283b0196e947d692ced8965ddce8588fbf86e3122341f816239b87bf755678
```

## 尚未完成／禁止過度宣稱

P0/P1 不等同研究計畫全部平台：PostgreSQL 真機、正式登入／OIDC、RLS、MQTT broker、Celery／scheduler、原 engine 真實資料執行、PI 科研核准、Mac arm64 資源實測、模型效能與管理效益均是後續驗收。所有合成資料只標示 `SYNTHETIC_ONLY`。

