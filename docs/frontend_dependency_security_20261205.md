# Frontend dependency security acceptance

- Date: 2026-12-05 (Asia/Taipei)
- Scope: `frontend/`
- Remediation: ran non-breaking `npm audit fix`, then upgraded `vitest` from the vulnerable 2.x line to `^5.1.2` because npm identified the remaining fix as a breaking-major upgrade.
- Final audit: `npm audit --json` reported **0 vulnerabilities** across 394 dependency entries.

## Verification

- `npm run test -- --run`: **5 passed**
- `npm run build`: **passed**
- `npm run test:e2e`: **6 passed**
- No `npm audit fix --force` was used.

The Vite bundle-size warning remains a performance follow-up, not a dependency security finding.
