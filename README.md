# Fold API

Use uv and Python 3.12+ with PostgreSQL. Run commands in this repo from PowerShell.

## Database

This workstation already has an isolated PostgreSQL 18 cluster in .pgdata on loopback port 55433. Django reads the random local password from .pgpass. Keep both private and untracked. After reboot, start it with

    & 'C:/Program Files/PostgreSQL/18/bin/pg_ctl.exe' -D .pgdata -l pg.log -o '-p 55433 -h 127.0.0.1' start

Stop with the same executable and arguments `-D .pgdata stop`.

For a fresh checkout, use Docker Compose instead. Set a persistent local password in your shell and reuse it for that volume.

    $env:PGPASSWORD = Read-Host 'Local database password'
    $env:PGPORT = '55432'
    docker compose up -d --wait
    docker compose exec db pg_isready -U money

The Docker and native databases are independent. To connect to another development server set PGHOST, PGPORT, PGUSER, PGPASSWORD and PGDATABASE. Tests need permission to create a temporary database.

## Run

    uv sync --locked
    uv run python manage.py migrate
    uv run python manage.py test
    uv run python manage.py runserver 127.0.0.1:8000

Start money-management-front separately. Development settings only. Before deployment configure SECRET_KEY, DEBUG=0, allowed hosts, HTTPS, secure cookies and appropriate database privileges.

## Ledger

GET /api/session/ returns user and CSRF token. Send X-CSRFToken with mutations. POST registers or logs in using mode, username and password. PATCH edits first_name and email. DELETE logs out.

POST /api/nodes/ accepts name and kind (account, wallet, income or expense). GET /api/entries/?month=2026-12 returns owned nodes, cumulative balances through month end and that month's entries. POST /api/entries/ accepts debit and credit node IDs, date (YYYY-MM-DD), positive decimal amount as a string and optional note.

Each entry represents two postings with one NUMERIC(18,2) USD amount. Debit increases an asset or expense. Credit decreases an asset or records income. Transfers pair two assets. Database constraints enforce distinct sides and positive amounts. The API enforces ownership and valid node kinds. Use the API for writes. Entry IDs can anchor future receipt attachments and participant allocations. Shared access and splits are outside this version.

## Transaction corrections

After switching to the Phase 2 branch, run `uv run python manage.py migrate` before starting Django. Migration 0002 adds the change log without rewriting existing transactions.

- GET /api/entries/{id}/ returns the posting, whether it is active, and earlier versions with edit timestamps.
- PUT /api/entries/{id}/ accepts the same full posting as POST. Use the returned ID for future edits. Omitted notes are cleared.
- DELETE /api/entries/{id}/ retires the posting and returns its ID. This is a logical deletion. Original amounts and notes remain in PostgreSQL for audit purposes.

Each correction locks the active posting and records its owner, timestamp and optional replacement in a single database transaction. An already retired ID returns HTTP 409 on another edit or deletion. Other users cannot inspect or retire it. Monthly activity and balances include only active postings. A date change applies to the corrected month and all later closing balances.

## Account and wallet lifecycle

Apply migration 0003 before using these endpoints. POST /api/nodes/ accepts optional opening_balance (decimal string) and opening_date (YYYY-MM-DD, required for nonzero amounts). A nonzero amount creates a read-only posting against a per-user equity node. This affects balances from the specified date without changing income or spending.

PATCH /api/nodes/{id}/ updates the owner's account or wallet name, icon, color or archived flag. Archived balances remain included. Restore an archived account before posting or revising transactions on it.

## Category and comparison API

Registration accepts an optional boolean `starters` (default true) to create 12 income and expense categories in the registration transaction. Existing users keep their categories. For the demo username, the session response includes `demo_month` with the latest active posting month when available.

Use POST /api/nodes/ for new categories and PATCH /api/nodes/<id>/ to change the name, icon, color or archived flag. Archived categories retain their history. GET /api/entries/?month=YYYY-MM returns previous.income and previous.spent as decimal strings for the preceding calendar month. Transfers, opening balances and retired postings are excluded.
