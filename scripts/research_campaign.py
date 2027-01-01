"""Large research campaigns from the command line (A-6.1, A-6.3). ``RESEARCH_ONLY``.

    python scripts/research_campaign.py plan DECLARATION.json
    python scripts/research_campaign.py --store FILE submit DECLARATION.json
    python scripts/research_campaign.py --store FILE run HASH [--workers N]      in this process
    python scripts/research_campaign.py --store FILE start HASH --log FILE       in the background
    python scripts/research_campaign.py --store FILE pause|cancel|status HASH
    python scripts/research_campaign.py --store FILE list [TEXT]
    python scripts/research_campaign.py --store FILE results HASH --sort net_return [--family F] [--market M] [--timeframe T]
    python scripts/research_campaign.py --store FILE compare HASH --by family
    python scripts/research_campaign.py --store FILE verify HASH --rank 1 [--sort net_return] [--detail]
    python scripts/research_campaign.py --store FILE export HASH OUT.jsonl
    python scripts/research_campaign.py --store FILE report HASH OUT.json

Recorded prices are read from ``--history-root`` or ``TRADE_PLATFORM_HISTORY_ROOT``, and the register of research is
``TRADE_PLATFORM_RESEARCH_REGISTRY``: the same folder and register as the page, so a declaration has one identity in both.
Such a campaign is exploratory, and running it records the searched time in the register.

``run`` and ``start`` also resume a paused, failed or interrupted campaign. The store is a discovery ledger, so
``scripts/research_evidence.py`` keeps it in the evidence vault; ``report`` writes the file that the page "Results" reads.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from trade_platform.campaign_data_v1 import DataRefused, HistoryV1
from trade_platform.campaign_definition_v1 import CampaignRefused, plan_v1
from trade_platform.campaign_runner_v1 import (
    SORTS_V1,
    CampaignError,
    CampaignStoreV1,
    compare_v1,
    exact_v1,
    export_v1,
    history_from_environment_v1,
    load_plan_v1,
    neighbourhood_v1,
    ranked_v1,
    run_v1,
    spawn_v1,
)
from trade_platform.research_registry_v1 import default_registry_v1


def _show(value: Any) -> None:
    print(json.dumps(value, indent=1, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--store", type=Path)
    parser.add_argument("--history-root", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "submit"):
        commands.add_parser(name).add_argument("declaration", type=Path)
    for name in ("run", "start", "pause", "cancel", "status", "results", "compare", "verify", "export", "report"):
        one = commands.add_parser(name)
        one.add_argument("campaign")
        if name == "run":
            one.add_argument("--workers", type=int)
        elif name == "start":
            one.add_argument("--log", type=Path, required=True)
        elif name in ("results", "verify"):
            one.add_argument("--sort", choices=SORTS_V1, default="net_return")
            one.add_argument("--family")
            one.add_argument("--market")
            one.add_argument("--timeframe")
            if name == "results":
                one.add_argument("--outcome", choices=("PASSED_SCREEN", "REJECTED"))
                one.add_argument("--offset", type=int, default=0)
                one.add_argument("--limit", type=int, default=20)
            else:
                one.add_argument("--rank", type=int, default=1)
                one.add_argument("--detail", action="store_true")
        elif name == "compare":
            one.add_argument("--by", choices=("family", "market", "timeframe", "strategy"), default="family")
        elif name in ("export", "report"):
            one.add_argument("target", type=Path)
    commands.add_parser("list").add_argument("text", nargs="?")
    args = parser.parse_args(argv)

    try:
        history = (history_from_environment_v1() if args.history_root is None
                   else HistoryV1(args.history_root, default_registry_v1(datetime.now(UTC)).path))
        if args.command == "plan":
            plan = plan_v1(json.loads(args.declaration.read_text()), history)
            _show({"campaign_hash": plan.campaign_hash, **plan.counts()})
            return 0
        if args.store is None:
            parser.error("--store is required")
        store = CampaignStoreV1(args.store)
        if args.command == "submit":
            _show(store.status(store.submit(plan_v1(json.loads(args.declaration.read_text()), history))))
        elif args.command == "run":
            _show(run_v1(store, args.campaign, workers=args.workers, history=history))
        elif args.command == "start":
            _show({"pid": spawn_v1(store, args.campaign, args.log, history=history)})
        elif args.command in ("pause", "cancel"):
            _show({"state": store.request(args.campaign, args.command.upper())})
        elif args.command == "status":
            _show({**store.status(args.campaign), "events": store.events(args.campaign)})
        elif args.command == "list":
            _show(store.listing(args.text))
        else:
            plan = load_plan_v1(store, args.campaign, history)
            if args.command == "results":
                _show(ranked_v1(store, plan, sort=args.sort, family=args.family, market=args.market, timeframe=args.timeframe,
                                outcome=args.outcome, offset=args.offset, limit=args.limit))
            elif args.command == "compare":
                _show(compare_v1(store, plan, by=args.by))
            elif args.command == "verify":
                found = ranked_v1(store, plan, sort=args.sort, family=args.family, market=args.market, timeframe=args.timeframe,
                                  offset=args.rank - 1, limit=1)["rows"]
                if not found:
                    raise CampaignError("no_such_setting")
                _show({"setting": found[0], "neighbourhood": neighbourhood_v1(store, plan, found[0]),
                       "exact": exact_v1(plan, found[0], detail=args.detail)})
            elif args.command == "export":
                _show({"rows": export_v1(store, plan, args.target)})
            else:
                report = store.ledger.report(plan)
                if report is None:
                    raise CampaignError("campaign_is_not_complete")
                with args.target.open("x", encoding="utf-8") as out:
                    json.dump(report, out, sort_keys=True)
                _show({"content_hash": report["content_hash"]})
    except (CampaignError, CampaignRefused, DataRefused) as error:
        print(f"Refused: {error.code}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
