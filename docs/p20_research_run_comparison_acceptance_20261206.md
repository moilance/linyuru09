# P20 研究工作比較分析驗收證據

- 驗收日期：2026-12-06（Asia/Taipei）
- 基線：P19 PR #21 已合併至 `main`
- 範圍：已驗證研究工作比較 API、React／Plotly 比較工作區、metrics／model cards／verification 來源追溯
- 資料狀態：合成資料與虛構研究工作；`SYNTHETIC_ONLY=true`
- 發布狀態：`scientific_release=false`、`prediction_release=false`、`release_state=LOCKED`

## P20 實作

1. 新增 `GET /api/v1/research-runs/compare`，由資料庫既有 `result_json` 產生研究工作比較資料與 Plotly figure。
2. 比較結果保留 job、snapshot、metrics count、model card count、verification status 與來源，不在前端硬編碼科研數值。
3. React 研究工作頁新增已驗證 run 的選取、Brier score 比較圖與摘要表格。
4. 新增 cross-project 404、read capability、release lock 與 API-derived metrics 測試。

## 驗收結果

```text
PYTHONPATH=. .venv/bin/python -m pytest -q tests_p20 tests_p19 tests_p18
8 passed, 2 warnings in 24.47s

PYTHONPATH=. .venv/bin/python -m pytest -q tests tests_p1 tests_p2 tests_p3 tests_p4 tests_p6 tests_p7 tests_p16 tests_p17 tests_p18 tests_p19 tests_p20
56 passed, 2 warnings in 73.22s

frontend: 5 passed
frontend TypeScript build: success
```

本機定向驗收通過；GitHub Actions CI 仍須在 PR runner 完成後確認。

P20 不改變原始科研引擎、研究假說、資料契約、PI 放行條件或 P7 release gate。
