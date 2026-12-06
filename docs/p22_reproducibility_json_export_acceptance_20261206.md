# P22 可重現研究 JSON dossier 匯出驗收證據

- 驗收日期：2026-12-06（Asia/Taipei）
- 基線：P21 PR #23 已合併至 `main`
- 範圍：verified research JSON dossier、匯出 audit、跨 project isolation、release lock
- 資料狀態：合成資料與虛構研究工作；`SYNTHETIC_ONLY=true`
- 發布狀態：`scientific_release=false`、`prediction_release=false`、`release_state=LOCKED`

## P22 實作

1. 新增 `GET /api/v1/analysis-jobs/{job_id}/exports.json`，輸出 schema versioned、redacted 的機器可讀研究 dossier。
2. dossier 包含 job、snapshot、source、report、model cards、metrics、verification、lifecycle 與 review；不包含 raw payload、token 或 secret。
3. React 研究草稿匯出區新增 JSON dossier 下載入口；CSV／PDF 行為不變。
4. JSON 匯出以 `RESEARCH_DRAFT_EXPORTED` audit event 記錄格式與 schema version，仍不解除 P7 release gate。

## 驗收結果

```text
PYTHONPATH=. .venv/bin/python -m pytest -q tests_p22 tests_p21 tests_p20
6 passed, 2 warnings in 1.07s

PYTHONPATH=. .venv/bin/python -m pytest -q tests tests_p1 tests_p2 tests_p3 tests_p4 tests_p6 tests_p7 tests_p16 tests_p17 tests_p18 tests_p19 tests_p20 tests_p21 tests_p22
60 passed, 2 warnings in 74.47s

frontend: 5 passed
frontend TypeScript build: success
```

本機定向驗收通過；GitHub Actions CI 仍須在 PR runner 完成後確認。

P22 不改變原始科研引擎、研究假說、資料契約、PI 放行條件或 P7 release gate。
