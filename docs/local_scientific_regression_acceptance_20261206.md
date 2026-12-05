# 本機科研功能與回歸驗收

- 日期：2026-12-06（Asia/Taipei）
- 基線：`main` merge commit `f76bcb194c5296c74eb0eaa3eeba3a3301022085`
- 範圍：研究 worker、資料契約、背景工作、審查／通知／匯出、P7 閘門、角色隔離與 React 前台
- 環境：零付費本機；科研輸出維持 `SYNTHETIC_ONLY`
- 驗收性質：`LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE`

## 後端與研究 worker

執行：

```text
.venv/bin/pytest -q tests tests_p1 tests_p2 tests_p3 tests_p4 tests_p6 tests_p7
```

結果：`42 passed`，只有既有 FastAPI `on_event` deprecation warnings，沒有測試失敗。

此回歸涵蓋：

- CSV／XLSX／IoT 共用資料契約、UTC、單位與 QC 邊界。
- 獨立研究 worker 呼叫保留研究引擎、輸出驗證與 `SYNTHETIC_ONLY` release lock。
- outbox、Celery dispatch seam、scheduler lease、watchdog 與錯誤通知。
- PI 審查、退回後版本 lineage、CSV／PDF 草稿匯出與 project scope。
- P7 release-gate、六種角色、跨 project 404、無效角色 403、寫入權限 403 與不存在的 publish path。

## React 前台

執行：

```text
cd frontend
npm run test -- --run
npm run build
```

結果：

- Vitest：`2 test files passed / 5 tests passed`
- Vite production build：成功
- release-gate、model card、verified metrics 與 Plotly 前台整合仍由 API 結果渲染，沒有新增前端硬編碼科研結果。

## P7 preflight 邊界確認

執行：

```text
.venv/bin/python run_p7_preflight.py --json
```

結果：命令以 exit code `1` 回傳 `BLOCKED`，共 15 個正式部署阻擋條件；`ASYNC_MODE` 為 `PASS`，`release_mutation` 為 `disabled_in_p7`。

本機仍缺少正式資料集、正式 OIDC、AWS Secret Manager、正式 PostgreSQL／RabbitMQ endpoint、加密備份目的地、監控告警證據與正式資料切換核准，因此這個 `BLOCKED` 結果是預期的安全狀態，不是測試失敗。

## 結論

最新 `main` 的本機科研功能回歸通過。研究 worker、驗證輸出、審查／匯出與前台呈現均可重跑；所有結果仍標示 `SYNTHETIC_ONLY`，`scientific_release=false`、`prediction_release=false`、`release_state=LOCKED`，沒有執行任何發布操作。

本紀錄不代表正式 IdP、AWS Secret Manager、正式資料集、雲端部署或正式科研發布驗收。
