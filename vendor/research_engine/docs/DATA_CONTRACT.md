# 共同研究資料契約

新連接器採本機CSV、JSON及SQLite分析快照；不取代原 Aim 1 六張核心表或 Aim 2/3 人工紀錄。原始輸入獨立、唯讀、新版本另建。每筆量測保留方法、單位、時間、原始來源、品質及資料權利。所有ISO 8601時間必須含時區，計算轉UTC。資料種類、來源、權利、品質與版本由PI審查。

## 目錄

`protocol.json`；`lab_development/`與`lab_validation/`（各含原Aim1六表、study.json及來源檔，study_id不同，正式獨立缸／批次由PI核對）；`lab_water.csv`（室內1小時實測鹽度均值，g/kg；不能把原water.csv的mOsm/kg當成g/kg）；`field_windows.csv`（已確認的環境事件窗與風險集合，事件群集、場、池、週期、共同水系，完整48小時追蹤及獨立健康事件ID）；`field_water.csv`（從事前基線至截點的合格小時資料及可得時間）；`field_features.csv`（每截點每特徵一個已按事前規則選定的候選值；多版本須由上游事前選定、保留原始與修訂紀錄）；`feature_release.csv`（方法與證據ID、核准人、核准時間、ENV或L3）；`sources.csv`（資料目錄內相對路徑及SHA-256，不讀取外部路徑）；相關原始來源及授權證據由研究者存放於受控目錄。

未追蹤的`y`留空；非事件不能有事件ID或事件時間，正事件需唯一識別且落在t0後48小時。活動中健康事件不進入新事件風險集合。`followup_complete=0`不是低風險，也不決定當下輸入可用性。新場不能共享開發或較晚測試場的水系；共同事件不可跨分割；同池主窗至少間隔48h。真實場域其他預測任務及非回復窗請使用原場域資料契約另作分析。資料最大年齡、允收基線變動及匹配誤差皆由PI在正式研究前鎖定，模板不預填正式值。空值保留，不填零。實際預報之發布、收件與有效期及影像／聲學原始摘要須以原 Aim 2 時間資格模板先核對；新串接器只讀已整理的核心欄位，沒有自動擷取、原始影像識別或病原診斷。

## 真實草稿核准

`integrated.py freeze` 產生整個資料目錄雜湊。`approval_real_template.json` 應置於資料目錄之外，填入實際manifest雜湊、權利、倫理、方法、獨立實驗、預先鎖定門檻、場域事件、分割、草稿授權、日期與核准人。兩個 `lab_*_approval_path` 使用原 Aim 1 核准格式，保存於受控目錄外的絕對路徑。若要使用E，另外提供確實先於相關場域截點完成的演變模型 artifact 雜湊、獨立場域橋接證據source_id、審查日期、確認旗標及實際鎖定時間；若缺少或未對應則不計算E。可先以不啟用E的草稿保存室內估計；真實前瞻研究不得回填原先沒有的模型。人工核准與時間是可稽核研究紀錄，不由程式證明。整合程式沒有真實研究資料驗收，正式使用前需要小型本機實測及統計複核。

## 產出與可追溯性

`lab_primary.json`及`lab_pointwise_effects.csv`為統計報告；`trajectory_model.json`保留開發效果、獨立驗證結果、實驗資料凍結雜湊、模型雜湊、版本及可得時間；`field_input_audit.csv`保留事件與匹配原因；`ml_features_asof.csv`與`labels_for_evaluation.csv`分開，嚴格模型特徵白名單；`model_cards.json`保留欄位、訓練索引雜湊、分割、L2強度與標準化係數，`model_coefficients.csv`供回算；`paired_predictions.csv`與`paired_deltas.csv`保留共同樣本與群集資格；`coverage.csv`區分排程、輸入與結局資格；`policy_summary.csv`只為合成離線回放；SQLite內保存標準化表、衍生表及分析結果快照，不是正式營運資料庫。輸入與輸出SHA-256、模型及程式版本均留存。每年另形成正式研究版本、資料字典、權利清冊、QC、備份還原測試與研究者核准。 
