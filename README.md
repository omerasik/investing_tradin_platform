# Trade Investing Panel

Private, safety-first investment intelligence and research platform.

> **SAFETY MANDATE:** This system is strictly research and paper-only. Live trading is hard-disabled. No broker execution credentials, real funds, or live order routing paths exist in this stack.

---

## Your own terminal

One command starts the terminal on your computer with real company filings and share prices:

```bash
python scripts/my_terminal.py
```

It needs [Docker Desktop](https://www.docker.com/products/docker-desktop) (running), [Python 3.12 or newer](https://www.python.org/downloads/),
[Node.js 20 or newer](https://nodejs.org/) and pnpm (`npm install --global pnpm`). The first start takes a few minutes and asks you to choose a password, and then three questions: a mail
address that the SEC wants to have from every program, your own key of the free Massive plan, and the day on which you accepted Massive's terms. Then the
browser opens. Ctrl+C in the window ends everything.

- **Prices** come by themselves after each trading day and **filings** once a day, while the terminal runs. The free price plan allows five requests a
  minute, so the first 21 shares take about 22 minutes. `refresh.log` says what was read and what failed.
- **More shares:** `python scripts/my_terminal.py --add QQQ` follows one more US company or fund.
- **Check your backup:** `python scripts/my_terminal.py --restore-drill` restores the newest copy of the database beside the real one, checks it and
  deletes it again. Your database is not changed.
- **Other answers:** `python scripts/my_terminal.py --sources` asks the three questions again, `--password` lets you choose another password.
- **Your data** is in `.trade_platform/my-terminal` in your home folder and in the Docker volume `my-trade-terminal_my_terminal_pgdata`. The
  database is copied to `backups` there before every start; the newest 14 copies stay. Copy that folder to another disk now and then.
- When your agreement with Massive ends, its prices must be deleted: `python scripts/share_prices.py purge --store <that folder>/share-prices`.

Only this computer can open it. It cannot place an order.

---

## Quick Start (Local Development)

### 1. Prerequisites
- **Docker Desktop** (or Docker Engine with Compose v2)
- **Python 3.12**
- **Node.js 20+** & **pnpm 10+** (or npm)

### 2. Environment Configuration
Copy the template configuration:
```bash
cp .env.example .env
```
*(Windows PowerShell: `Copy-Item .env.example .env`)*

Default local credentials:
- **Operator Dashboard Password / Secret**: `local-dev-view-password`
- **Dashboard URL**: `http://localhost:3000`
- **FastAPI Backend URL**: `http://localhost:8000`
- **PostgreSQL Port**: `5439` (default chosen to avoid host 5432 port collisions)

### 3. One-Command Launch
Launch the complete stack (PostgreSQL, schema migrations, FastAPI backend, Next.js dashboard):

- **Linux / macOS**:
  ```bash
  ./scripts/dev.sh
  ```
- **Windows (PowerShell)**:
  ```powershell
  .\scripts\dev.ps1
  ```
- **Cross-Platform (Python)**:
  ```bash
  python scripts/dev.py
  ```

To launch the same local-only stack with the deterministic Module 1B synthetic
engineering scenario, use:

```bash
python scripts/dev.py --reset-db --demo
```

To operate the research terminal (`/terminal`) over the real acquired windows,
studies, frozen candidates and Decimal reruns, serve the research database
instead of the fixture database (it is migrated to head, never seeded or reset):

```bash
python scripts/dev.py --research
```

For an independent, disposable, read-only Lite terminal using retained historical
BTC/ETH/SOL archive subset, without opening or migrating the research database:

```powershell
.venv\Scripts\python scripts/terminal_lite.py prepare
.venv\Scripts\python scripts/terminal_lite.py prepare-window --from 2026-08-01 --to 2026-08-14
.venv\Scripts\python scripts/terminal_lite.py verify --subset subsets/2026-08-01_2026-08-14
.venv\Scripts\python scripts/terminal_lite.py activate --subset subsets/2026-08-01_2026-08-14
.venv\Scripts\python scripts/terminal_lite.py serve
```

Open `http://127.0.0.1:3011/terminal`. The generated login password is
`dashboard_password` in `~/.trade_platform/terminal-lite/settings.local.json`.
This uses PostgreSQL 16 on **5441**, API **8011**, a separate volume and the current
schema. Only the first `prepare` is a database bootstrap; on an existing Lite
host start with `prepare-window`. The selected 1–14 August 2026 UTC window has
20,160 verified minute bars per market. The prior one-day root remains available
for rollback, and the 16 MiB evidence ceiling is unchanged.
The separately invoked `python scripts/terminal_lite_research.py run` produces
one bounded BTC breakout study; repeat runs are idempotent. Results are gross,
SEARCH_NON_AUTHORITATIVE and development-only on 14 days, with unverified costs
and no profitability validation. Unsupported results remain unavailable; all
API research commands and execution stay disabled. See the **Research Terminal Lite** section of
[the deployment runbook](docs/DEPLOYMENT_RUNBOOK.md#research-terminal-lite)
for resource measurements, stop instructions and the independent Railway path.

The dashboard safely shows explicit unavailable states on a fresh database.
Deployment-owned `web/dashboard.config.json` remains an optional override for
pinning a specific authority record; it is not required for PostgreSQL
Feature, Scorecard, Regime, Portfolio Construction, News, or SRE discovery.

Once healthy, open `http://localhost:3000` in your browser. You will be redirected to the secure login page (`/login`). Sign in with your configured password (`local-dev-view-password`).

---

## Safe Browser Authentication

The dashboard uses a secure server-side session cookie architecture:
- **HttpOnly & SameSite=Lax**: The session token (`dashboard_session`) is signed using HMAC-SHA256 and stored in an HttpOnly cookie with strict 8-hour expiry.
- **Zero Secrets in URLs**: Query string authentication tokens (such as `?token=...`) are rejected.
- **Zero Secrets in DOM**: Backend operator bearer tokens are held exclusively by the Next.js server runtime and are never reflected to browser JavaScript, DOM attributes, or `localStorage`.
- **Sign Out**: A header "Sign Out" button securely invalidates the session cookie and redirects to `/login`.
- **Fail-Closed**: In production mode (`NODE_ENV=production`), default fallback secrets are rejected at startup.

---

## Stopping and Resetting

- **Graceful Shutdown**:
  Press `Ctrl+C` in the terminal running `scripts/dev.py`. Child processes (FastAPI and Next.js) will terminate cleanly while preserving PostgreSQL data on disk.
- **Destructive Database Reset**:
  To wipe local development state and rebuild the database from scratch:
  ```bash
  python scripts/dev.py --reset-db
  ```

`--reset-db` is guarded to the local Docker PostgreSQL DSN. `--demo` never
contacts a data provider or broker and seeds only `SYNTHETIC / DEMO /
ENGINEERING EVIDENCE`.

---

## Troubleshooting

| Issue | Resolution |
| :--- | :--- |
| **Docker daemon not running** | Start Docker Desktop or verify `docker info` succeeds before running `scripts/dev.py`. |
| **Port conflict on 5439, 8000, or 3000** | Pass custom ports: `python scripts/dev.py --postgres-port 5440 --api-port 8001 --port 3001`. |
| **Missing Python dependencies** | Run `.venv\Scripts\python -m pip install -e ".[dev]"` (Windows) or `source .venv/bin/activate && pip install -e ".[dev]"` (Unix). |
| **Missing Frontend dependencies** | Run `cd web && pnpm install`. |

---

## Architecture & Verification

The canonical plan is `docs/MASTER_ROADMAP.md`; requirement IDs and past evidence are in `docs/MASTER_ROADMAP_HISTORY.md`. Technical details for Module 1A are in `docs/MODULE_1A_RUNNABLE_LOCAL_AUTH.md`. For what is being worked on right now, read `docs/current-phase.yaml` rather than the roadmap — `docs/CURRENT_STATUS.md` is a superseded 2026-08-31 snapshot.

To run quality gates manually:
```bash
# Python quality gates
python -m compileall -q src tests migrations scripts
ruff check src tests migrations scripts
python scripts/check_mypy_baseline.py
bandit -q -r src/trade_platform
detect-secrets-hook --baseline .secrets.baseline $(git ls-files -- . ':!.secrets.baseline')
python -m unittest discover -s tests -v

# Frontend quality gates (in web/)
pnpm exec tsc --noEmit
pnpm lint
pnpm test:session
pnpm audit --audit-level high
pnpm exec next build
```
