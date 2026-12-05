# P7 角色隔離與發布閘門負向驗收

- 日期：2026-12-06（Asia/Taipei）
- 範圍：本機 FastAPI runtime、六種角色、project scope、寫入權限與發布閘門負向路徑
- 環境：零付費本機、API `127.0.0.1:8000`、`SYNTHETIC_MODE=true`
- 驗收性質：`LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE`

## Runtime 探測結果

對既有研究工作 `job_7cd6bc87021e4a7da8649d8e728cf5a6` 執行實際 HTTP request。所有同 project 的允許角色都只能讀取閘門狀態，沒有任何角色可以藉由此 endpoint 發布結果。

| 案例 | HTTP | 判定 |
|---|---:|---|
| viewer / same project / release-gate | 200 | `BLOCKED`, `LOCKED`, `can_publish=false` |
| importer / same project / release-gate | 200 | `BLOCKED`, `LOCKED`, `can_publish=false` |
| analyst / same project / release-gate | 200 | `BLOCKED`, `LOCKED`, `can_publish=false` |
| pi / same project / release-gate | 200 | `BLOCKED`, `LOCKED`, `can_publish=false` |
| qc_reviewer / same project / release-gate | 200 | `BLOCKED`, `LOCKED`, `can_publish=false` |
| system_admin / same project / release-gate | 200 | `BLOCKED`, `LOCKED`, `can_publish=false` |
| viewer / other project / release-gate | 404 | project scope 隱藏研究工作 |
| 不允許角色 `operator` / release-gate | 403 | API 拒絕無效角色 |
| viewer / `POST .../publish` | 404 | P7 沒有發布 mutation API |
| viewer / 有效 CSV / imports preflight | 403 | 沒有 `import` 權限 |
| analyst / IoT event | 403 | 沒有 `import` 權限 |

Runtime 同時回報 `database_mode=postgresql`、`synthetic_mode=true`、`scientific_release_locked=true`。`synthetic_mode=true` 是本機測試設定，不代表正式資料或正式部署。

## 可重跑測試

執行：

```text
.venv/bin/pytest -q tests_p7/test_release_gate.py tests_p7/test_role_isolation_negative.py tests_p4/test_role_api_negative.py
```

結果：`9 passed`。測試包含：

- 六種允許角色讀取同 project P7 閘門，但結果固定為 `BLOCKED / LOCKED`。
- 跨 project release-gate 回 404。
- 無效角色回 403。
- 不存在的發布路徑回 404，確認 P7 沒有發布 mutation API。
- viewer 匯入與 analyst IoT 寫入在 API 邊界回 403。
- 合成資料即使研究工作完成或 PI 核准，也不能解除發布鎖。

## 結論

本次 P7 角色隔離與負向驗收通過。研究結果仍為 `SYNTHETIC_ONLY`，發布閘門仍為 `BLOCKED`、`RELEASE LOCKED`，沒有執行任何發布操作。

本紀錄不代表正式 IdP、Secret Manager、正式資料集或雲端部署驗收。
