"""Refresh SEC filings for the company list (plan by default; see sec_fundamentals_refresh_v1).

    SEC_USER_AGENT="<application> <contact address>" python scripts/sec_fundamentals.py --archive <directory>

Add ``--execute`` to write to the database named by ``--dsn-env``. Only a database on this machine is accepted.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from trade_platform.persistence import PersistenceError, PostgresDatabase
from trade_platform.pit_fundamentals import PitFundamentalError
from trade_platform.postgres_audit import PostgresAuditStore
from trade_platform.professional_instruments import InstrumentMasterError
from trade_platform.provider_ingestion_runner_v1 import LOCAL_HOSTS
from trade_platform.sec_edgar import SecEdgarClient, SecEdgarError
from trade_platform.sec_fundamentals_refresh_v1 import (
    LiveFetcherV1,
    RefreshTargetV1,
    ReplayFetcherV1,
    ResponseArchiveV1,
    SecRefreshError,
    parse_company_list_v1,
    run_refresh_v1,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--companies", type=Path, default=Path(__file__).with_name("sec_companies.json"))
    parser.add_argument("--archive", type=Path, required=True, help="directory for the exact SEC responses")
    parser.add_argument("--receipt", type=Path, help="also write the receipt to this new file")
    parser.add_argument("--replay", type=Path, help="read the responses of this receipt from the archive, not from SEC")
    parser.add_argument("--execute", action="store_true", help="write to the database")
    parser.add_argument("--dsn-env", default="POSTGRES_DSN", help="environment variable holding the database address")
    args = parser.parse_args(argv)
    try:
        if args.receipt and args.receipt.exists():
            raise SecRefreshError("receipt_file_exists")
        companies = parse_company_list_v1(args.companies.read_bytes())
        archive = ResponseArchiveV1(args.archive)
        fetcher = (ReplayFetcherV1(json.loads(args.replay.read_bytes()), archive) if args.replay
                   else LiveFetcherV1(SecEdgarClient(), archive))
        target = None
        if args.execute:
            dsn = os.environ.get(args.dsn_env, "")
            if urlparse(dsn).hostname not in LOCAL_HOSTS:
                raise SecRefreshError("database_must_be_on_this_machine")
            database = PostgresDatabase(dsn)
            target = RefreshTargetV1(
                database, PostgresAuditStore(database), started_at=datetime.now(UTC),
                authorization_reference="operator-command://scripts/sec_fundamentals.py")
        receipt = run_refresh_v1(companies, fetcher, target=target)
    except (SecRefreshError, SecEdgarError, PitFundamentalError, InstrumentMasterError, PersistenceError,
            OSError, ValueError) as error:
        print(json.dumps({"status": "REFUSED", "error": str(error)[:200]}))
        return 2
    text = json.dumps(receipt, indent=2, sort_keys=True)
    if args.receipt:
        args.receipt.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if receipt["status"] == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())
