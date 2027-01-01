"""Your own terminal on this computer, with real filings and prices. One command:

    python scripts/my_terminal.py                 start it (the first start prepares everything and asks a few questions)
    python scripts/my_terminal.py --add QQQ       follow one more US company or fund
    python scripts/my_terminal.py --sources       answer the questions about the data sources again
    python scripts/my_terminal.py --password      choose another password

Needs Python 3.12 or newer, Node.js 20 or newer and Docker Desktop. Everything it keeps is in ``~/.trade_platform/my-terminal``
(settings, prices, filings, backups) and in the Docker volume of its database. The terminal can be opened from this computer only.
Research and paper use: nothing here can place an order.

While it runs, it asks for the prices of each finished session and for new filings by itself (``refresh.log`` says what it did).
It also makes and tests new trading strategies by itself for ten minutes in every half hour, on one processor core (``search.log``).
At each start it saves a copy of the database, and one of the files of the searches and the tracking (without prices), before it
changes anything; the newest 14 of each are kept.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
import venv
import webbrowser
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NoReturn
from urllib.parse import quote, urlparse

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
HOME = Path.home() / ".trade_platform" / "my-terminal"
SETTINGS, LIST, PRICES = HOME / "settings.json", HOME / "list.json", HOME / "share-prices"
FILINGS, FILINGS_RECEIPT, BACKUPS = HOME / "sec-responses", HOME / "sec-receipt.json", HOME / "backups"
TRACKING, SEARCH = HOME / "forward-tracking", HOME / "auto-search"
CAMPAIGNS = HOME / "campaigns"
TERMS = "https://massive.com/legal/market-data-terms-of-service"
DB_PORT, API_PORT, WEB_PORT = 5443, 8010, 3010
KEEP_BACKUPS = 14
REFRESH_SECONDS = 1800
ONE_CORE = {name: "1" for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS")}
LOW_PRIORITY = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)  # exists on Windows only; elsewhere the search lowers itself
PACKAGES = ("-e", ".[analytics]", "alembic>=1.14,<2")


def say(text: str) -> None:
    print(text, flush=True)


def stop(text: str) -> NoReturn:
    print(f"\nSTOPPED: {text}", file=sys.stderr, flush=True)
    raise SystemExit(1)


def run(command: list[str], failure: str, *, cwd: Path = ROOT, env: dict[str, str] | None = None) -> str:
    done = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if done.returncode != 0:
        stop(f"{failure}\n{(done.stdout + done.stderr)[-2000:]}")
    return done.stdout


# -- this program's own packages ---------------------------------------------------------------------------------------


def venv_python() -> Path:
    return ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_packages() -> None:
    """Install the Python packages once per version of the repository and go on inside ``.venv``."""
    if sys.version_info < (3, 12):
        stop(f"Python 3.12 or newer is needed; this is {sys.version.split()[0]}. https://www.python.org/downloads/")
    python = venv_python()
    if not python.exists():
        say("First start: preparing Python (a few minutes)...")
        venv.create(ROOT / ".venv", with_pip=True)
    stamp = ROOT / ".venv" / "my-terminal.stamp"
    wanted = hashlib.sha256((ROOT / "pyproject.toml").read_bytes() + repr(PACKAGES).encode()).hexdigest()
    if not stamp.exists() or stamp.read_text() != wanted:
        say("Installing the Python packages...")
        run([str(python), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", *PACKAGES], "The Python packages could not be installed.")
        stamp.write_text(wanted)
    if Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        inside = subprocess.Popen([str(python), str(Path(__file__).resolve()), *sys.argv[1:]])
        signal.signal(signal.SIGTERM, lambda *_: inside.terminate())
        while True:
            try:
                raise SystemExit(inside.wait())
            except KeyboardInterrupt:
                continue  # Ctrl+C reached the inner program too; it closes everything before it ends


# -- settings ----------------------------------------------------------------------------------------------------------


def ask_sources(settings):
    from trade_platform.own_terminal_v1 import OwnTerminalError, with_sources_v1
    today = datetime.now(UTC).date()
    while True:
        say("\nData sources. Press Enter to leave one out; 'python scripts/my_terminal.py --sources' asks again.\n"
            "1. Company filings (SEC, free). The SEC asks every program for a mail address in case of problems. It is sent to the SEC only.")
        contact = input("   Your mail address: ")
        say(f"2. Share prices (Massive, free plan 'Stocks Basic'). Needs your own account and that you accepted its terms:\n   {TERMS}")
        key = getpass.getpass("   Your key (it stays invisible while you paste it): ")
        accepted = input("3. The day on which you accepted these terms (year-month-day, such as 2026-12-31): ") if key.strip() else ""
        try:
            return with_sources_v1(settings, sec_contact=contact, massive_key=key, accepted_on=accepted, today=today)
        except OwnTerminalError as error:
            say(f"\nThat did not work: {str(error).replace('_', ' ')}. Once more, please.")


def ask_password(settings):
    """The person chooses it, so it never has to be shown."""
    from trade_platform.own_terminal_v1 import (
        MIN_LENGTH_V1,
        OwnTerminalError,
        new_settings_v1,
        with_password_v1,
    )
    say(f"\nChoose a password to sign in to your terminal, with at least {MIN_LENGTH_V1} characters. Use one that you use nowhere else.\n"
        "It stays invisible while you type.")
    while True:
        password = getpass.getpass("   Password: ")
        if password != getpass.getpass("   Once more: "):
            say("   The two were different. Once more, please.")
            continue
        try:
            return new_settings_v1(password) if settings is None else with_password_v1(settings, password)
        except OwnTerminalError:
            say(f"   It needs at least {MIN_LENGTH_V1} characters and no space at the start or end.")


def own_settings(ask: bool, new_password: bool = False):
    from trade_platform.own_terminal_v1 import (
        OwnTerminalError,
        load_settings_v1,
        save_settings_v1,
    )
    try:
        settings = load_settings_v1(SETTINGS)
    except OwnTerminalError as error:
        stop(f"{SETTINGS} cannot be read ({error}). It holds the password of your database, so it is not replaced.")
    first = settings is None
    if first or new_password:
        settings = ask_password(settings)
    if first or ask:
        settings = ask_sources(settings)
    if first or ask or new_password:
        save_settings_v1(SETTINGS, settings)
    return settings


def price_client(settings):
    from trade_platform.massive_eod_v1 import MassiveClientV1
    return MassiveClientV1(settings.massive_key)


def price_store(settings):
    """The store of the prices. Its licence record carries the day that the person gave."""
    from datetime import date

    from trade_platform.massive_eod_v1 import PriceStoreV1
    store = PriceStoreV1(PRICES)
    if not (PRICES / "LICENCE.json").exists():
        store.begin(terms_accepted_on=date.fromisoformat(settings.massive_terms_accepted_on), today=datetime.now(UTC).date())
    return store


def add(symbol: str) -> int:
    from trade_platform.massive_eod_v1 import MassiveError, last_finished_session_v1
    from trade_platform.own_terminal_v1 import (
        OwnTerminalError,
        add_v1,
        company_list_v1,
        load_list_v1,
        save_list_v1,
    )
    from trade_platform.sec_fundamentals_refresh_v1 import SecRefreshError
    settings = own_settings(False)
    if not settings.massive_key:
        stop("Adding a share needs the price source. Run: python scripts/my_terminal.py --sources")
    try:
        found = add_v1(load_list_v1(LIST), symbol.strip().upper(), price_client(settings).fetch, last_finished_session_v1(datetime.now(UTC)))
        company_list_v1((ROOT / "scripts" / "sec_companies.json").read_bytes(), found)
    except (OwnTerminalError, MassiveError, SecRefreshError) as error:
        stop(f"{symbol} was not added: {error}")
    save_list_v1(LIST, found)
    say(f"{symbol.strip().upper()} was added. Its data comes with the next refresh, within half an hour while the terminal runs.")
    return 0


# -- database ----------------------------------------------------------------------------------------------------------


def compose(settings, *args: str, failure: str) -> str:
    env = {**os.environ, "MY_TERMINAL_DB_PASSWORD": settings.database_password, "MY_TERMINAL_DB_PORT": str(DB_PORT)}
    return run(["docker", "compose", "-f", str(ROOT / "compose.mine.yml"), *args], failure, env=env)


def start_database(settings) -> str:
    if shutil.which("docker") is None:
        stop("Docker Desktop is needed for the database: https://www.docker.com/products/docker-desktop")
    if subprocess.run(["docker", "info"], capture_output=True, check=False).returncode != 0:
        stop("Docker Desktop is installed but not running. Start it, wait until it is ready and try again.")
    compose(settings, "up", "--detach", "--wait", failure="The database did not start.")
    return f"postgresql://my_terminal:{quote(settings.database_password)}@127.0.0.1:{DB_PORT}/my_terminal"


def back_up(settings) -> None:
    """A whole copy, checked for being readable, before anything is changed."""
    import psycopg
    with psycopg.connect(DSN, connect_timeout=5) as connection:
        found = connection.execute("SELECT to_regclass('public.alembic_version')").fetchone()
    if found is None or found[0] is None:
        return  # a new, empty database
    BACKUPS.mkdir(parents=True, exist_ok=True)
    name = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}.dump"
    inside = f"/tmp/{name}"  # nosec B108 - a path inside the database container
    compose(settings, "exec", "-T", "postgres", "pg_dump", "-U", "my_terminal", "-d", "my_terminal", "-Fc", "-f", inside, failure="The backup failed.")
    compose(settings, "exec", "-T", "postgres", "pg_restore", "--list", inside, failure="The backup cannot be read.")
    compose(settings, "cp", f"postgres:{inside}", str(BACKUPS / f"{name}.partial"), failure="The backup could not be copied.")
    compose(settings, "exec", "-T", "postgres", "rm", inside, failure="The backup could not be tidied up.")
    (BACKUPS / f"{name}.partial").chmod(0o600)
    os.replace(BACKUPS / f"{name}.partial", BACKUPS / name)
    for old in sorted(BACKUPS.glob("20*Z.dump"))[:-KEEP_BACKUPS]:
        old.unlink()
    say(f"Backup saved: {BACKUPS / name}")


def restore_drill(settings) -> int:
    """Restore the newest copy into a scratch database beside the real one, check it, and delete it. The real database is not touched."""
    copies = sorted(BACKUPS.glob("20*Z.dump"))
    if not copies:
        stop("There is no backup yet. The second start of the terminal makes the first one.")
    newest, scratch = copies[-1], "restore_drill"
    inside = f"/tmp/drill-{newest.name}"  # nosec B108 - a path inside the database container

    def database(*args: str, failure: str) -> str:
        return compose(settings, "exec", "-T", "postgres", *args, failure=failure)

    try:
        compose(settings, "cp", str(newest), f"postgres:{inside}", failure="The backup could not be copied back.")
        database("dropdb", "-U", "my_terminal", "--if-exists", scratch, failure="The scratch database could not be cleared.")
        database("createdb", "-U", "my_terminal", scratch, failure="The scratch database could not be made.")
        database("pg_restore", "-U", "my_terminal", "-d", scratch, "--exit-on-error", inside, failure=f"RESTORE FAILED: {newest}")
        ask = ("psql", "-U", "my_terminal", "-d", scratch, "-v", "ON_ERROR_STOP=1", "-At", "-c")
        version = database(*ask, "SELECT version_num FROM alembic_version", failure="The restored copy has no schema version.").strip()
        tables = database(*ask, "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'",
                          failure="The restored copy could not be read.").strip()
        if not version:
            stop(f"The restored copy has no schema version: {newest}")
    finally:
        # A tidy-up that fails must not hide why the drill failed; the next drill clears what is left.
        for command in (("dropdb", "-U", "my_terminal", "--if-exists", scratch), ("rm", "-f", inside)):
            try:
                database(*command, failure="The drill could not be tidied up.")
            except SystemExit:
                pass
    say(f"Restore drill passed: {newest}\n  Schema {version}, {tables} tables. Your database was not changed.")
    return 0


def back_up_research() -> None:
    """The searches and the tracking keep their own files, which the copy of the database does not hold."""
    import sqlite3

    from trade_platform.own_terminal_v1 import OwnTerminalError, save_research_v1, spare_research_v1

    BACKUPS.mkdir(parents=True, exist_ok=True)
    keep_evidence()  # first, and on its own: one damaged file must not keep the sound ones out of the vault
    target = BACKUPS / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-research.zip"
    try:
        saved = save_research_v1({"auto-search": SEARCH, "forward-tracking": TRACKING, **({"campaigns": CAMPAIGNS} if CAMPAIGNS.exists() else {})}, target)
    except (OwnTerminalError, OSError, sqlite3.Error) as error:
        say(f"WARNING: not every file of the searches was saved ({error}). The older copies in {BACKUPS} are kept.")
        return
    if saved:
        spare, gone = spare_research_v1(list(BACKUPS.glob("20*Z-research.zip")), KEEP_BACKUPS)
        for old in spare:
            old.unlink()
        say(f"Research saved: {target}")
        if gone:
            say(f"WARNING: these files of earlier searches are no longer there: {', '.join(gone)}. The copies in {BACKUPS} that hold them are kept.")


def keep_evidence() -> None:
    """The same files, checked one by one, in the vault of evidence (A-1), with the register of research that every engine shares."""
    from trade_platform.research_evidence_v1 import KNOWN_UNAVAILABLE_V1, collect_v1
    from trade_platform.research_registry_v1 import REGISTRY_VARIABLE_V1

    registry = Path(os.environ.get(REGISTRY_VARIABLE_V1) or Path.home() / ".trade_platform" / "research-registry.sqlite")
    folders = {"auto-search": SEARCH, "forward-tracking": TRACKING, **({"registry": registry} if registry.exists() else {})}
    try:
        bundle = collect_v1(HOME / "evidence", folders, now=datetime.now(UTC), unavailable=KNOWN_UNAVAILABLE_V1)
    except Exception as error:  # noqa: BLE001 - the vault must never stop the terminal from starting; it says so instead
        say(f"WARNING: the vault of evidence could not be written ({type(error).__name__}: {error}). The terminal starts anyway.")
        return
    refused = [one["path"] for one in bundle["left_out"] if one["reason"] not in ("provider_data", "not_evidence", "unknown_kind", "folder_missing")]
    unknown = [one["path"] for one in bundle["left_out"] if one["reason"] == "unknown_kind"]
    say(f"Evidence kept: {len(bundle['items'])} files in {HOME / 'evidence'}.")
    if refused:
        say(f"WARNING: these files failed their check and were not kept: {', '.join(refused)}.")
    if unknown:
        say(f"Not kept, of no kind the vault knows: {', '.join(unknown)}.")


def migrate() -> None:
    run([sys.executable, "-m", "alembic", "upgrade", "head"], "The database could not be brought up to date. Your data was saved before this step.",
        env={**os.environ, "POSTGRES_DSN": DSN, "PYTHONPATH": str(ROOT / "src")})


# -- the refresh, a process of its own ---------------------------------------------------------------------------------


def follow(note) -> None:
    """The forward tracking with virtual money and its 30-day pilot. It needs no key, and its trouble must not stop prices and filings."""
    from trade_platform.binance_vision_um_history_v1 import BinanceHistoryError
    from trade_platform.forward_tracking_v1 import ForwardTrackingError
    from trade_platform.prospective_pilot_v1 import update_pilot_v1
    from trade_platform.research_registry_v1 import RegistryError, default_registry_v1

    try:
        now = datetime.now(UTC)
        new, report = update_pilot_v1(TRACKING, default_registry_v1, now, pause=lambda: time.sleep(0.1))
        if new:
            note(tracking=report["state"], through=report["through"], new_files=new)
    except (BinanceHistoryError, ForwardTrackingError, RegistryError, OSError) as error:
        note(problem=f"forward tracking: {str(error)[:200]}")


def refresh() -> int:
    import psycopg

    from trade_platform.massive_eod_v1 import (
        MassiveError,
        fetch_shares_v1,
        last_finished_session_v1,
    )
    from trade_platform.own_terminal_v1 import (
        company_list_v1,
        filings_due_v1,
        load_list_v1,
        prices_due_v1,
        register_funds_v1,
        shares_v1,
        write_private_v1,
    )
    from trade_platform.persistence import PostgresDatabase
    from trade_platform.postgres_audit import PostgresAuditStore
    from trade_platform.sec_edgar import SecEdgarClient
    from trade_platform.sec_fundamentals_refresh_v1 import (
        LiveFetcherV1,
        RefreshTargetV1,
        ResponseArchiveV1,
        parse_company_list_v1,
        run_refresh_v1,
    )

    def note(**what: object) -> None:
        say(json.dumps({"at": datetime.now(UTC).isoformat(timespec="seconds"), **what}))

    settings, own = own_settings(False), load_list_v1(LIST)
    follow(note)
    body = company_list_v1((ROOT / "scripts" / "sec_companies.json").read_bytes(), own)
    database, companies = PostgresDatabase(DSN), parse_company_list_v1(body)
    try:
        if new := register_funds_v1(database, own.funds, datetime.now(UTC)):
            note(funds=new)
        if settings.sec_contact and filings_due_v1(FILINGS_RECEIPT, companies.sha256, datetime.now(UTC)):
            note(filings="started")
            target = RefreshTargetV1(database, PostgresAuditStore(database), started_at=datetime.now(UTC),
                                     authorization_reference="operator-command://scripts/my_terminal.py")
            receipt = run_refresh_v1(companies, LiveFetcherV1(SecEdgarClient(user_agent=f"own-terminal {settings.sec_contact}"),
                                                              ResponseArchiveV1(FILINGS)), target=target)
            write_private_v1(FILINGS_RECEIPT, receipt)
            note(filings=receipt["status"], companies=receipt["company_counts"],
                 problems=[[row["symbol"], row["reason"]] for row in receipt["companies"] if row["status"] != "OK"])
        if settings.massive_key:
            store, shares, now = price_store(settings), shares_v1(body, own), datetime.now(UTC)
            if prices_due_v1(store, shares, now):
                last = last_finished_session_v1(now)
                note(prices="started", shares=len(shares), minutes_at_most=round(len(shares) * 5 * 12.5 / 60))
                done = fetch_shares_v1(shares, last - timedelta(days=729), last, price_client(settings).fetch, store, reuse=True)
                note(prices=done["status"], shares=done["counts"], last=done["last"],
                     problems=[[row["symbol"], row["reason"]] for row in done["shares"] if row["status"] == "FAILED"])
    except (MassiveError, ValueError, OSError, RuntimeError, psycopg.Error) as error:
        note(problem=f"{type(error).__name__}: {str(error)[:200]}")
        return 1
    finally:
        database.close()
    return 0


# -- the terminal ------------------------------------------------------------------------------------------------------


def web_fingerprint() -> str:
    """What the site is built from. A new version of the repository gives a new one."""
    digest = hashlib.sha256()
    folders = [WEB / "app", *(WEB / name for name in ("components", "lib", "public", "i18n") if (WEB / name).exists())]
    files = [path for folder in folders for path in folder.rglob("*") if path.is_file()]
    files += [path for path in WEB.iterdir() if path.is_file() and path.suffix in (".ts", ".json", ".yaml", ".mjs") and not path.name.startswith("dashboard.config")
              and path.name not in ("next-env.d.ts", "tsconfig.tsbuildinfo")]
    for path in sorted(files):
        digest.update(path.relative_to(WEB).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def prepare_site() -> str:
    node = shutil.which("node")
    if node is None:
        stop("Node.js 20 or newer is needed: https://nodejs.org/")
    stamp, wanted = WEB / ".next" / "my-terminal.stamp", web_fingerprint()
    if stamp.exists() and stamp.read_text() == wanted:
        return node
    pnpm = shutil.which("pnpm") or shutil.which("corepack")
    if pnpm is None:
        stop("pnpm is needed. Run: npm install --global pnpm")
    say("Building the site (a few minutes, only after a new version)...")
    install = [pnpm, *(["pnpm"] if Path(pnpm).stem == "corepack" else []), "install", "--frozen-lockfile"]
    run(install, "The parts of the site could not be installed.", cwd=WEB, env={**os.environ, "CI": "true"})
    run([node, str(WEB / "node_modules/next/dist/bin/next"), "build"], "The site could not be built.", cwd=WEB)
    stamp.write_text(wanted)
    return node


def answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as reply:  # nosec B310 - an address of this computer
            return reply.status == 200
    except (urllib.error.URLError, OSError):
        return False


def end(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


def busy_port() -> int | None:
    for port in (API_PORT, WEB_PORT):
        if answers(f"http://127.0.0.1:{port}/health/live") or answers(f"http://127.0.0.1:{port}/login"):
            return port
    return None


def refuse_a_second_start() -> None:
    """Before anything else: a second start must neither change the database of the open terminal nor stop it on its way out."""
    port = busy_port()
    if port is not None:
        stop(f"Something already answers on port {port}. Is the terminal already open? http://127.0.0.1:{WEB_PORT}")


def serve(settings, node: str, *, open_browser: bool) -> int:
    inherited = {name: value for name, value in os.environ.items() if not name.startswith(("TRADE_PLATFORM_", "POSTGRES_", "MASSIVE_", "SEC_"))}
    origin, api = f"http://127.0.0.1:{WEB_PORT}", f"http://127.0.0.1:{API_PORT}"
    logs = {name: (HOME / f"{name}.log").open("ab") for name in ("api", "site", "refresh", "search")}
    config = HOME / "site.json"  # keeps a dashboard.config.json of development out of it
    config.write_text(json.dumps({"api_base_url": api, "dashboard_origin": origin}), encoding="utf-8")
    server = {**inherited, "PYTHONPATH": str(ROOT / "src"), "POSTGRES_DSN": DSN, "TRADE_PLATFORM_OPERATOR_TOKEN": settings.operator_token,
              "TRADE_PLATFORM_ENVIRONMENT": "local_research", "TRADE_PLATFORM_SHARE_PRICE_STORE": str(PRICES),
              "TRADE_PLATFORM_FORWARD_TRACKING": str(TRACKING), "TRADE_PLATFORM_AUTO_SEARCH": str(SEARCH),
              "TRADE_PLATFORM_EVIDENCE_VAULT": str(HOME / "evidence"), "TRADE_PLATFORM_HISTORY_ROOT": str(Path.home() / ".trade_platform" / "binance-vision"),
              "TRADE_PLATFORM_CAMPAIGNS": str(CAMPAIGNS)}
    site = {**inherited, "TRADE_PLATFORM_DASHBOARD_CONFIG_PATH": str(config), "TRADE_PLATFORM_OPERATOR_TOKEN": settings.operator_token,
            "TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN": settings.password, "TRADE_PLATFORM_SESSION_SECRET": settings.session_secret,
            "TRADE_PLATFORM_ENVIRONMENT": "LOCAL"}
    parts: dict[str, subprocess.Popen[bytes]] = {}
    updating: subprocess.Popen[bytes] | None = None
    searching: subprocess.Popen[bytes] | None = None
    try:
        parts["api"] = subprocess.Popen([sys.executable, "-m", "uvicorn", "trade_platform.dev_app:create_dev_app", "--factory", "--host", "127.0.0.1",
                                         "--port", str(API_PORT), "--log-level", "warning"], cwd=ROOT, env=server, stdout=logs["api"], stderr=logs["api"])
        parts["site"] = subprocess.Popen([node, str(WEB / "node_modules/next/dist/bin/next"), "start", "-H", "127.0.0.1", "-p", str(WEB_PORT)],
                                         cwd=WEB, env=site, stdout=logs["site"], stderr=logs["site"])
        until = time.monotonic() + 90
        while not (answers(f"{api}/health/ready") and answers(f"{origin}/login")):
            if time.monotonic() > until or any(part.poll() is not None for part in parts.values()):
                stop(f"The terminal did not come up. {HOME / 'api.log'} and {HOME / 'site.log'} say why.")
            time.sleep(0.5)
        say(f"\n  Your terminal:  {origin}\n  Sign in with the password that you chose.\n\n  Prices and filings are refreshed by themselves"
            f" ({HOME / 'refresh.log'}).\n  Leave this window open. Ctrl+C ends the terminal.\n")
        if open_browser:
            webbrowser.open(origin)
        next_refresh = next_search = 0.0
        while True:
            for name, part in parts.items():
                if part.poll() is not None:
                    stop(f"A part of the terminal ended by itself. {HOME / (name + '.log')} says why.")
            if time.monotonic() >= next_refresh and (updating is None or updating.poll() is not None):
                next_refresh = time.monotonic() + REFRESH_SECONDS
                updating = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--refresh", "--database", DSN_ENV], cwd=ROOT,
                                            env={**inherited, "PYTHONPATH": str(ROOT / "src"), DSN_ENV: DSN}, stdout=logs["refresh"], stderr=logs["refresh"])
            if time.monotonic() >= next_search and (searching is None or searching.poll() is not None):
                next_search = time.monotonic() + REFRESH_SECONDS
                searching = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "auto_search.py"), "--root", str(SEARCH), "--tracking", str(TRACKING), "--minutes", "10"], cwd=ROOT,
                                             env={**inherited, **ONE_CORE}, stdout=logs["search"], stderr=logs["search"], creationflags=LOW_PRIORITY)
            time.sleep(1)
    except KeyboardInterrupt:
        say("\nClosing the terminal...")
        return 0
    finally:
        for part in (*parts.values(), *(part for part in (updating, searching) if part)):
            end(part)
        for log in logs.values():
            log.close()


DSN = ""
DSN_ENV = "MY_TERMINAL_DSN"


def main(argv: list[str] | None = None) -> int:
    global DSN
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--add", metavar="SYMBOL", help="follow one more US company or fund")
    parser.add_argument("--sources", action="store_true", help="answer the questions about the data sources again")
    parser.add_argument("--password", action="store_true", help="choose another password")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    parser.add_argument("--restore-drill", action="store_true", help="check that the newest backup can be restored; your database is not changed")
    parser.add_argument("--refresh", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--database", metavar="VARIABLE", help="use the PostgreSQL of this computer that this environment variable names, without Docker "
                        "and without backups")
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT / "src"))
    if args.add:
        return add(args.add)
    if args.database:
        DSN = os.environ.get(args.database, "")
        if urlparse(DSN).hostname not in ("127.0.0.1", "localhost", "::1"):
            stop("The database must be on this computer.")
    if args.refresh:
        return refresh()
    if args.restore_drill:
        if args.database:
            stop("The restore drill needs the database of this program, without --database.")
        running = busy_port() is not None
        settings = own_settings(False)
        start_database(settings)
        try:
            return restore_drill(settings)
        finally:
            if not running:
                compose(settings, "stop", failure="The database did not stop.")
    refuse_a_second_start()
    settings = own_settings(args.sources, args.password)
    if not args.database:
        say("Starting the database...")
        DSN = start_database(settings)
        back_up(settings)
    back_up_research()
    HOME.chmod(0o700)
    migrate()
    node = prepare_site()
    try:
        return serve(settings, node, open_browser=not args.no_browser)
    finally:
        if not args.database:
            compose(settings, "stop", failure="The database did not stop.")


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal.default_int_handler)  # a start from a script may have switched it off
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    ensure_packages()
    sys.exit(main())
