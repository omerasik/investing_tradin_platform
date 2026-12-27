"""Test one declared investment rule on the stored filings and share prices (see investment_trial_v1). Never uses the network.

    python scripts/investment_trial.py identity
    python scripts/investment_trial.py run --prices <store of share_prices.py> --filings <archive of sec_fundamentals.py>
        --filings-receipt <its receipt> --report <new file>

``identity`` checks the declaration (``investment_trial.json``) and prints its identity; do that, and keep it, before any result.
``run`` needs prices of exactly the declared days: a store that goes further is refused, so later days cannot slip in. The report
holds no price, and the figures of the companies are rounded so that none can be calculated exactly; still keep it private.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from trade_platform.investment_backtest_v1 import CompanyV1
from trade_platform.investment_trial_v1 import (
    InvestmentTrialV1,
    TrialDataV1,
    parse_investment_trial_v1,
    run_investment_trial_v1,
    trial_symbols_v1,
)
from trade_platform.massive_eod_v1 import (
    MassiveError,
    PriceStoreV1,
    SharePricesV1,
    ShareV1,
    stored_shares_v1,
)
from trade_platform.nyse_calendar_v1 import NEW_YORK_V1, nyse_sessions_v1
from trade_platform.research_registry_uses_v1 import investment_trial_uses_v1, register_uses_v1
from trade_platform.research_registry_v1 import RegistryError, default_registry_v1
from trade_platform.rule_strategy_engine_v1 import RuleStrategyEngineError
from trade_platform.rule_strategy_v1 import RuleStrategyRefused
from trade_platform.sec_edgar import SecEdgarError
from trade_platform.sec_fundamentals_refresh_v1 import (
    ReplayFetcherV1,
    ResponseArchiveV1,
    SecRefreshError,
    filed_facts_v1,
    parse_company_list_v1,
    read_company_v1,
)
from trade_platform.session_bars_v1 import SessionPriceV1, session_bars_v1
from trade_platform.strategy_lab_study_v1 import identity_hash_v1

HERE = Path(__file__).parent


def code_sha256() -> str:
    """The exact code that is running, this script included, so that a report names it even where no version was raised."""
    digest = hashlib.sha256()
    for path in (Path(__file__), *sorted((HERE.parent / "src" / "trade_platform").glob("*.py"))):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def prices_from(item: SharePricesV1, first: date) -> tuple[SessionPriceV1, ...]:
    """The prices from the declared first session on. Days missing before it change nothing; one missing after it is refused."""
    if any(day >= first for day in item.missing):
        raise RuleStrategyEngineError("sessions_missing_in_the_declared_period")
    return tuple(price for price in item.prices if price.opened.astimezone(NEW_YORK_V1).date() >= first)


def read_data(trial: InvestmentTrialV1, companies_file: Path, store: PriceStoreV1, archive: Path, receipt_file: Path) -> TrialDataV1:
    """Everything the trial needs, from the exact answers on file. Refuses another list, another period and a missing share."""
    listed = parse_company_list_v1(companies_file.read_bytes())
    if listed.sha256 != trial.document["company_list_sha256"]:
        raise RuleStrategyEngineError("company_list_is_not_the_declared_one")
    prices_receipt, filings_receipt = store.newest_receipt(with_prices=True), json.loads(receipt_file.read_bytes())
    if date.fromisoformat(prices_receipt["first"]) > trial.first or prices_receipt["last"] != str(trial.last):
        raise RuleStrategyEngineError("prices_are_not_of_the_declared_period")
    if prices_receipt.get("splits_from") != str(trial.splits_from):
        raise RuleStrategyEngineError("splits_do_not_start_on_the_declared_day")
    if (filings_receipt["status"], filings_receipt["company_list_sha256"], filings_receipt["min_filing_date"]) != (
            "OK", listed.sha256, str(listed.min_filing_date)):
        raise RuleStrategyEngineError("filings_receipt_is_incomplete_or_of_another_list")
    symbol, _, venue = trial.document["fund"].partition(":")
    wanted = {ShareV1(item.symbol, item.venue, item.cik10) for item in listed.companies} | {ShareV1(symbol, venue, None)}
    shares = {item.share: item for item in stored_shares_v1(store, prices_receipt)}
    if set(shares) != wanted:
        raise RuleStrategyEngineError("shares_are_not_the_declared_ones")
    traded = {key: prices_from(item, trial.first) for key, item in shares.items()}
    calendar, fetcher = nyse_sessions_v1(trial.first, trial.last), ReplayFetcherV1(filings_receipt, ResponseArchiveV1(archive))
    known_at = datetime.fromisoformat(filings_receipt["started_at"])
    found, industries, left_out = [], {}, {}
    for item in listed.companies:
        key = ShareV1(item.symbol, item.venue, item.cik10)
        evidence = read_company_v1(item, listed.min_filing_date, fetcher)
        facts, refused = filed_facts_v1(item, evidence, instrument_id=item.symbol, known_at=known_at)
        industries[item.symbol] = evidence.submissions.industry
        if refused:
            left_out[item.symbol] = [list(row) for row in refused]
        found.append(CompanyV1(item.symbol, item.symbol, traded[key][0].opened, traded[key], shares[key].actions(item.symbol), facts))
    fund = ShareV1(symbol, venue, None)
    return TrialDataV1(
        calendar, tuple(found), industries, symbol, session_bars_v1(calendar, traded[fund], shares[fund].actions(symbol), currency="USD"), known_at,
        {"prices_invented": bool(store.licence().get("invented")), "prices_read_at": prices_receipt["started_at"],
         "prices": {item.share.symbol: item.evidence_sha256() for item in shares.values()},
         "sessions": len(calendar.sessions), "splits": sum(len(item.splits) for item in shares.values()),
         "earlier_splits": {item.share.symbol: [[str(split.day), str(split.ratio)] for split in item.earlier_splits]
                            for item in shares.values() if item.earlier_splits}, "code": code_sha256(),
         "dividends": sum(len(item.dividends) for item in shares.values()), "filings_read_at": filings_receipt["started_at"],
         "filings": {row["symbol"]: identity_hash_v1(row["responses"]) for row in filings_receipt["companies"]}, "filings_left_out": left_out})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("identity", "run"))
    parser.add_argument("--trial", type=Path, default=HERE / "investment_trial.json")
    parser.add_argument("--companies", type=Path, default=HERE / "sec_companies.json")
    parser.add_argument("--prices", type=Path)
    parser.add_argument("--filings", type=Path)
    parser.add_argument("--filings-receipt", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    try:
        trial = parse_investment_trial_v1(json.loads(args.trial.read_bytes()))
        told: dict[str, Any] = {"status": "OK", "trial": trial.identity, "strategy": trial.strategy.content_hash,
                                "first": str(trial.first), "last": str(trial.last)}
        if args.step == "run":
            if None in (args.prices, args.filings, args.filings_receipt, args.report):
                raise RuleStrategyEngineError("name_the_prices_the_filings_their_receipt_and_the_report")
            if args.report.exists():
                raise RuleStrategyEngineError("report_exists")
            data = read_data(trial, args.companies, PriceStoreV1(args.prices), args.filings, args.filings_receipt)
            # The one look is recorded in the shared register before the rule is run (A-3); a refusal stops it here.
            now = datetime.now(UTC)
            register_uses_v1(default_registry_v1(now), investment_trial_uses_v1(trial, trial_symbols_v1(data)), now=now, independent=True)
            report = run_investment_trial_v1(trial, data)
            args.report.write_text(json.dumps(report, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
            told |= {"report": report["content_hash"], "verdict": report["verdict"], "reasons": report["reasons"], "chance": report["luck"]["chance"],
                     "net_return": {name: row["net_return"] for name, row in report["scenarios"][1]["accounts"].items()}}
    except RuleStrategyRefused as error:
        print(json.dumps({"status": "REFUSED", "error": [reason.message for reason in error.reasons]}))
        return 2
    except (RuleStrategyEngineError, MassiveError, SecRefreshError, SecEdgarError, RegistryError, OSError, ValueError, KeyError) as error:
        print(json.dumps({"status": "REFUSED", "error": str(error)[:200]}))
        return 2
    print(json.dumps(told, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
