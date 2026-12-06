# P21 研究來源與可重現性 dossier 驗收證據

- 驗收日期：2026-12-06（Asia/Taipei）
- 基線：P20 PR #22 已合併至 `main`
- 範圍：snapshot manifest、source artifact hash、研究引擎、verification、lifecycle 與 PI review 關聯
- 資料狀態：合成資料與虛構研究工作；`SYNTHETIC_ONLY=true`
- 發布狀態：`scientific_release=false`、`prediction_release=false`、`release_state=LOCKED`

## P21 實作

1. 新增 `GET /api/v1/analysis-jobs/{job_id}/provenance`，回傳 project-scoped、redacted 的研究可重現性 dossier。
2. 將 snapshot manifest、原始 source artifact SHA-256、mapping version、研究引擎 entrypoint、verification、lifecycle 與 PI review 串成單一讀取模型。
3. React 研究工作頁新增「研究來源與可重現性」面板；不回傳 raw payload、token 或 secret，不在前端推導科研結果。
4. 新增 artifact hash、verification、release lock 與跨 project 隔離測試；Chromium E2E 驗證 dossier 可見。

## 驗收結果

```text
PYTHONPATH=. .venv/bin/python -m pytest -q tests_p21 tests_p20 tests_p19
6 passed, 2 warnings in 0.92s

PYTHONPATH=. .venv/bin/python -m pytest -q tests tests_p1 tests_p2 tests_p3 tests_p4 tests_p6 tests_p7 tests_p16 tests_p17 tests_p18 tests_p19 tests_p20 tests_p21
58 passed, 2 warnings in 78.61s

frontend: 5 passed
frontend TypeScript build: success
```

本機定向驗收通過；GitHub Actions CI 仍須在 PR runner 完成後確認。

P21 不改變原始科研引擎、研究假說、資料契約、PI 放行條件或 P7 release gate。
