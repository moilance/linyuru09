# Public repository credential cleanup

- Date: 2026-12-05 (Asia/Taipei)
- Repository: `moilance/linyuru09`
- Scope: current public working tree and CI test setup

## Changes

- Removed fixed local OIDC passwords from the tracked Keycloak realm.
- Added `scripts/generate_local_oidc_fixtures.py`; it creates ignored realm and Playwright fixture files using `AQUA_E2E_TEST_PASSWORD` or a CSPRNG-generated value.
- Changed Playwright role E2E and `run_local_oidc_acceptance.py` to read the generated fixture instead of embedding account passwords.
- Removed public defaults for HS256, Celery, PostgreSQL runtime-role, RabbitMQ and Keycloak admin credentials.
- CI now generates ephemeral OIDC/admin credentials and random local secret fixtures without printing their values.

## Verification

- Current-tree scan found no tracked `.env`, private key, database, AWS key, token, or previous fixed test-password literal.
- Backend suite: **27 passed**.
- Frontend unit tests: **5 passed**.
- Frontend build: **passed**.
- Chromium E2E remains validated by the GitHub Actions run after this change.

The previous public Git history contains the old synthetic test values. They were not production credentials, but removing them from history would require a separate history rewrite and force-push; this change does not rewrite history.
