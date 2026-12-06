# P11 本機雙通道資料收件與科研驗收證據

- 驗收日期：2026-12-06（Asia/Taipei）
- 基線：最新 `main`（PR #12 合併後）
- 執行環境：本機 FastAPI、PostgreSQL、RabbitMQ、Keycloak、Vite、Chromium；零付費
- 資料狀態：合成資料與虛構設備；`SYNTHETIC_ONLY=true`
- 發布狀態：`release_state=LOCKED`、`scientific_release=false`、`prediction_release=false`

## 本階段完成

1. React 前台新增 API 驅動的「資料收件」、「品質管理」及「時間序列」工作區。
2. 人工 CSV／Excel Preflight、確認提交、批次狀態、QC 計數與 source provenance 在同一資料契約下呈現。
3. 虛構 IoT 事件可由前台送出，後端先持久化再回應 `ACCEPTED`；前台時間序列以 API 回傳的 PostgreSQL observation query 結果繪製 Plotly。
4. `sequence_no` 契約限制為 PostgreSQL `INTEGER` 可接受範圍；超界輸入回傳 422，不進入資料庫。
5. 通知浮層在手機版不再攔截導覽按鈕點擊；關閉按鈕仍可操作。

## 實際驗收結果

### 前端

```text
npm run test -- --run
Test Files  2 passed (2)
Tests       5 passed (5)

npm run build
✓ built in 7.65s
```

Build 僅有 Plotly bundle 超過 500 kB 的既有非阻斷警告。

### 後端

```text
.venv/bin/pytest -q tests_p1 tests_p2 tests_p3 tests_p4 tests_p6 tests_p7
40 passed, 2 warnings in 51.61s
```

新增契約測試確認 IoT `sequence_no=2147483648` 回傳 HTTP 422。

### Chromium 瀏覽器 E2E

```text
AQUA_E2E_FIXTURE_FILE=storage/local_test_fixtures/role-fixtures.json npm run test:e2e
14 passed (16.6s)
```

測試涵蓋 desktop Chrome 與 mobile Chromium，並涵蓋六種角色既有隔離測試。Importer 流程實際完成：

1. CSV 檔案選取與 Preflight，狀態為 `READY`。
2. 確認提交，回應 `QC_PASS`。
3. 前台顯示 API 回傳的 SHA-256 與原始來源保留狀態。
4. 虛構 IoT 事件收到「持久化後回應：`ACCEPTED`」。
5. 品質管理頁顯示 `QC PASS observations`、批次 QC 狀態及 `ORIGINAL RETAINED`。
6. 時間序列頁顯示 API 回傳資料的 Plotly 圖表、PostgreSQL observation query 來源及 `no gap smoothing`。

## 問題與修正紀錄

第一輪 P11 E2E 發現前台使用毫秒級 `Date.now()` 作為 PostgreSQL `INTEGER` 的 `sequence_no`，導致資料庫整數溢位；同時將平行 desktop／mobile 測試資料改為專案唯一識別，避免測試 dedupe 互相污染。第二輪發現手機通知浮層攔截導覽點擊，改為僅通知關閉按鈕接收點擊。修正後完整 E2E 為 14/14 通過。

## 科研與發布限制

本次驗收只證明資料收件、品質管理、來源追溯、權限隔離與互動式時間序列呈現流程可運作；沒有把合成資料當成真實科研結果，也沒有新增或開啟任何研究結果發布能力。P7 發布閘門仍維持鎖定，科研引擎、模型卡與驗證放行條件未被改寫。

## 下一步

以本次 P11 證據為基礎，建立 GitHub 分支與 PR，讓乾淨 runner 重新執行前端、後端與 Chromium 驗收；PR 合併後再進入下一個零付費本機科研功能階段。
