"""Writes the report of a real, small strategy search on generated prices: PATH MARKET SEED."""
import json
import sys
import tempfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from trade_platform.alpha_discovery_v1 import CampaignV1, DiscoveryLedgerV1, GatesV1, bars_hash_v1, run_campaign_v1
from trade_platform.alpha_hypotheses_v1 import library_v1
from trade_platform.rule_strategy_engine_v1 import CostAssumptionsV1
from trade_platform.synthetic_markets_v1 import synthetic_market_v1

bars = synthetic_market_v1(seed=1_003, bars=3_700, persistence=0.35)
report = run_campaign_v1(
    bars,
    CampaignV1(market=sys.argv[2], synthetic=True, bars_hash=bars_hash_v1(bars), hypotheses=library_v1(conditions=("always",)),
               costs=CostAssumptionsV1(*map(Decimal, ("0.05", "0.01", "0.02", "0", "0"))),
               gates=GatesV1(alpha=0.1, minimum_trades=20, maximum_overfit=0.5, minimum_neighbours=0.5, cost_stress=Decimal(2)),
               search_start=251, search_stop=2_666, validation_start=2_666, validation_stop=3_700, variants_per_hypothesis=40,
               seed=int(sys.argv[3]), draws=199, folds=3, incomplete_bars=0),
    DiscoveryLedgerV1(Path(tempfile.mkdtemp()) / "ledger.sqlite"), now=datetime.now(UTC))
assert report is not None
Path(sys.argv[1]).write_text(json.dumps(report, indent=1), encoding="utf-8")
print(report["candidates"], len(report["results"]))
