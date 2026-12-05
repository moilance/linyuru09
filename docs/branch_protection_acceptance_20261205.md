# main branch protection acceptance

- Date: 2026-12-05 (Asia/Taipei)
- Repository: `moilance/linyuru09`
- Branch rule: `main`
- Configuration surface: GitHub Settings → Branches → Classic branch protection rule

## Configured requirements

- Pull request required before merging
- One approval required
- Required status check: `role-permissions` from GitHub Actions
- Branch must be up to date before merging
- Force pushes and branch deletion disabled

## Observed result

- GitHub displayed `Branch protection rule created.` after saving.
- The `main` rule is listed in the repository branch settings.
- GitHub displays `Not enforced` because this is a private repository under the current GitHub Free account; enforcement requires moving to a GitHub Team or Enterprise organization account, or changing repository visibility.

## CI evidence

- Workflow run: `47502768900`
- Job `role-permissions`: completed with conclusion `success`
- Backend negative-permission tests, frontend unit/build checks, and six-role Chromium E2E all passed.

This file records configuration and observed enforcement status; it does not claim protected-branch enforcement while GitHub reports `Not enforced`.
