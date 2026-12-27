"""End-of-day prices of the company list from Massive (see massive_eod_v1). Needs an account of your own.

    python scripts/share_prices.py begin --store <directory> --terms-accepted-on 2026-12-31
    MASSIVE_API_KEY="<key>" python scripts/share_prices.py fetch --store <directory> --fund SPY:ARCX [--first <day>] [--last <day>]
    python scripts/share_prices.py check --store <directory>
    python scripts/share_prices.py purge --store <directory> --ended-on 2027-12-31 --confirm

``begin`` records the day on which you accepted the provider's terms yourself, for personal use. ``check`` reads the newest
receipt again without the network. Without ``--last`` a fetch goes up to the newest finished session; a permission for a fixed
period needs both days, and nothing after ``--last`` is asked for. ``--splits-from`` asks for splits, and only for splits,
from an earlier day on: a number of shares in an older report needs them. ``purge`` deletes the stored prices when the licence has
ended; without ``--confirm`` it only says what it would delete.

The terminal reads the same directory when TRADE_PLATFORM_SHARE_PRICE_STORE names it: portfolios are then valued at every close.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from trade_platform.massive_eod_v1 import (
    KEY_VARIABLE_V1,
    MassiveClientV1,
    MassiveError,
    PriceStoreV1,
    ShareV1,
    fetch_shares_v1,
    last_finished_session_v1,
    stored_shares_v1,
)
from trade_platform.sec_fundamentals_refresh_v1 import SecRefreshError, parse_company_list_v1

#: The free plan reaches back two years.
DAYS_BACK = 729


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("begin", "fetch", "check", "purge"))
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--terms-accepted-on", type=date.fromisoformat)
    parser.add_argument("--companies", type=Path, default=Path(__file__).with_name("sec_companies.json"))
    parser.add_argument("--fund", action="append", default=[], metavar="SYMBOL:EXCHANGE")
    parser.add_argument("--first", type=date.fromisoformat)
    parser.add_argument("--last", type=date.fromisoformat)
    parser.add_argument("--splits-from", type=date.fromisoformat)
    parser.add_argument("--ended-on", type=date.fromisoformat)
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args(argv)
    store, now = PriceStoreV1(args.store), datetime.now(UTC)
    try:
        if args.step == "begin":
            if args.terms_accepted_on is None:
                raise MassiveError("terms_accepted_on_missing")
            store.begin(terms_accepted_on=args.terms_accepted_on, today=now.date())
            report = store.licence()
        elif args.step == "fetch":
            store.check_licence()
            companies = parse_company_list_v1(args.companies.read_bytes()).companies
            shares = [ShareV1(item.symbol, item.venue, item.cik10) for item in companies]
            for item in args.fund:
                symbol, _, venue = item.partition(":")
                shares.append(ShareV1(symbol, venue, None))
            last = args.last or last_finished_session_v1(now)
            report = fetch_shares_v1(shares, args.first or last - timedelta(days=DAYS_BACK), last,
                                     MassiveClientV1(os.environ.get(KEY_VARIABLE_V1, "")).fetch, store, splits_from=args.splits_from)
        elif args.step == "check":
            receipt = store.newest_receipt()
            report = {"status": receipt["status"], "read_again": [item.share.symbol for item in stored_shares_v1(store, receipt)]}
        elif args.confirm:
            if args.ended_on is None:
                raise MassiveError("ended_on_missing")
            report = store.purge(ended_on=args.ended_on, now=now)
        else:
            report = {"status": "PLAN", "files_to_delete": len(store.stored_files())}
    except (MassiveError, SecRefreshError, OSError) as error:
        print(json.dumps({"status": "REFUSED", "error": str(error)[:200]}))
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report.get("status", "OK") in ("OK", "PLAN") else 1


if __name__ == "__main__":
    sys.exit(main())
