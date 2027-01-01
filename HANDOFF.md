# Fold | Money management handoff

## Start here

Fold is a personal finance app with a double-entry ledger. Phase 1 is complete. Phase 2 includes transaction corrections, account management and the UI refinement across all four dashboard pages. **Monthly budgets are the proposed next milestone. No budget implementation or branch exists yet.**

The workspace contains two independent Git repositories. Both are clean and tracking `origin/phase-2/ui-ux-refinement` at handoff. The following commits were pushed and verified on GitHub.

| Repository | Implementation commit | Local development branch | Commits ahead at snapshot |
| --- | --- | --- | --- |
| [money-management-front](https://github.com/ali-arshadi/money-management-front) | [f0c6c8b](https://github.com/ali-arshadi/money-management-front/commit/f0c6c8b72b8d63339471adfad59b3d0280fd2f80) | `521ec31` | 4 |
| [money-management-back](https://github.com/ali-arshadi/money-management-back) | [21725bf](https://github.com/ali-arshadi/money-management-back/commit/21725bf2457d03fb89d49a71295ac1d38c08f377) | `233e93f` | 3 |

The intended workflow is feature branches → `development` → `main`. Phase 2 work is stacked on the refinement branches. Before starting budgets, fetch both remotes and compare their tips. Prefer integrating refinement into development through review first. If that is still pending, base `phase-2/budget-management` on the refinement tip in each repo to retain all Phase 2 changes. No merge or deployment was performed.

## Run locally on this Windows workstation

Start both PowerShell terminals in the parent folder containing the two repositories. Use the existing global PostgreSQL 18 installation and the backend's uv environment. Keep the native cluster, local passwords and environment files private.

**Terminal 1 — API and database**

```powershell
Set-Location money-management-back
$pg = 'C:/Program Files/PostgreSQL/18/bin/pg_ctl.exe'
& $pg -D .pgdata status
if ($LASTEXITCODE -eq 3) {
    & $pg -D .pgdata -l pg.log -o '-p 55433 -h 127.0.0.1' start
}
$env:PGPORT = '55433'
$env:PGPASSWORD = Get-Content .pgpass
uv sync --locked
uv run python manage.py migrate
uv run python manage.py runserver 127.0.0.1:8000
```

**Terminal 2 — web app**

```powershell
Set-Location money-management-front
# On a fresh checkout or after dependency changes
npm.cmd ci
npm.cmd run dev
```

Open [Fold](http://127.0.0.1:3000) and choose **Try demo**. The shared editable user is `demo`. It opens on the latest month with active entries. The button depends on `NEXT_PUBLIC_DEMO_PASSWORD` in the frontend's ignored `.env.local`. This value is exposed to the browser, so use only disposable demo data. A fresh database needs its own demo user and sample entries. Use a separate user for destructive testing.

**Fresh checkout or Docker** — see [backend setup](https://github.com/ali-arshadi/money-management-back/blob/21725bf2457d03fb89d49a71295ac1d38c08f377/README.md) and [frontend setup](https://github.com/ali-arshadi/money-management-front/blob/f0c6c8b72b8d63339471adfad59b3d0280fd2f80/README.md). Use Python 3.12+, uv and Node 22.19+. Compose starts PostgreSQL on port 55432. The local native cluster uses 55433. These databases have separate data. Next proxies `/api` to Django on port 8000.

## Verification

Last recorded results across the refinement work were 20 passing Playwright cases, 10 passing Django tests, passing frontend arithmetic checks and a successful production build. Browser coverage used Edge on desktop and emulated widths of 320, 375 and 430 pixels. This handoff documents those runs. No physical-device or production deployment validation is claimed.

Run from the workspace root in a separate PowerShell terminal with native PostgreSQL running.

```powershell
Set-Location money-management-back
$env:PGPASSWORD = Get-Content .pgpass
$env:PGPORT = '55433'
$env:E2E_PORT = '55433'
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py test
# Existing isolated browser database. Create it first on a fresh install.
$env:PGDATABASE = 'fold_e2e'
uv run python manage.py migrate
Remove-Item Env:PGDATABASE
Set-Location ../money-management-front
npm.cmd test
npm.cmd run build
npm.cmd run e2e -- --workers=3
```

Playwright runs its own servers on 3100 and 8001. It creates unique users in `fold_e2e`. For Docker, use 55432 for both port variables and follow the frontend README for database creation. Keep browser tests isolated from the shared demo and production.

## Code map and product conventions

| Area | Where to start |
| --- | --- |
| Authentication, profiles, demo and theme | Frontend `app/page.tsx`, `app/api.ts`. Django session cookies and CSRF headers. |
| Navigation, month selection, forms and queries | `app/dashboard.tsx`, `app/ledger.ts`, `app/calculator.tsx`. TanStack Query, React Hook Form and Zod. |
| Overview and Spending | `app/insights.tsx`, `app/spending.tsx`. Daily bars, category ring and links into filtered Activity. |
| Activity | `app/activity.tsx`, `app/transaction-actions.tsx`. Search, sorting, date groups, filtered totals, revisions, duplication and confirmed deletion. |
| Accounts and categories | `app/accounts.tsx`, `app/categories.tsx`, `app/appearance.tsx`. Opening balances, icons, colors, archive and restore. |
| Shared UI | `app/globals.css`, `app/privacy.tsx`, `components/ui/responsive-dialog.tsx`. Next.js App Router, TypeScript, Tailwind and shadcn/ui. Read frontend `AGENTS.md` before editing. |
| API and storage | Backend `ledger/models.py`, `ledger/views.py`, `ledger/migrations/`. Django REST Framework and PostgreSQL. Latest migration is 0003. |
| Tests | Backend `ledger/tests.py`. Frontend `test.mjs`, `phase1.spec.ts`, `checklist.spec.ts`, `playwright.config.ts`. |

Keep Overview chart-free and visually quiet. Use the existing emerald accents, Geist type, light and dark themes, and green income and rose expense amounts. Keep amounts on one line where possible. Desktop uses a sidebar and centered dialogs. Mobile uses bottom navigation, a central add button and bottom sheets. Preserve keyboard alternatives to gestures, reduced motion and hidden amounts. Privacy mode masks displayed amounts while notes, percentages and editable fields remain visible.

## Ledger rules to preserve

- USD only. PostgreSQL stores `NUMERIC(18,2)`. The API exchanges two-decimal strings. Use Python Decimal and frontend bigint cents via `app/money.ts`. Keep floating point out of monetary arithmetic.
- Each posting has one positive amount and distinct debit and credit nodes owned by the same user. An expense debits the category and credits an asset. Income debits an asset and credits the category. Transfers move value between assets.
- `GET /api/entries/?month=YYYY-MM` supplies owned nodes, closing balances, active entries for that month and prior-month totals. Balances are cumulative. Monthly spending excludes opening balances, transfers and retired entries.
- Edits retire the old entry and create a replacement. Deletion retires the entry. Preserve the audit history and use the returned replacement ID. Recalculate both affected months after cross-month edits. Archived balances still count. Historical expenses remain visible after category archiving.
- Use owner-scoped queries, CSRF on writes and transactional updates. Do not use real financial data in the shared demo. Production settings and credentials still need separate hardening.

## Proposed next milestone — monthly budgets

1. Define owner-scoped monthly limits, one overall and optionally one per expense category. Establish uniqueness for both scopes and decide how to represent an unset versus a zero limit. Keep limits separate from ledger postings.
2. Add migrations, validated API endpoints and tests for ownership, duplicate limits, invalid amounts, month boundaries and archived categories. Derive usage from active expenses. Overall spending includes expenses in categories without individual limits.
3. Support copying limits from the previous month. Decide how to handle existing limits before overwriting anything. Copy limits only.
4. Show spent, remaining and overspent amounts with category colors, progress bars and accessible warnings at 80% and 100%. Keep Overview compact and put detailed breakdowns in Spending. Respect amount privacy.
5. Test exact threshold values, refunds if supported later, edits, deletions, transfers, opening balances, cross-month corrections, and the existing desktop and mobile flows. Confirm budget totals agree with Spending.

The budget design is a proposal. No API contract has been approved. Later candidates include recurring transactions, savings goals and expanded analytics. Receipt scanning and shared expenses remain future work.
