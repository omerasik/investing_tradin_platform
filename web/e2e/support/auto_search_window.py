"""An automatic search over invented markets, and one strategy followed on invented days, both made by the real calculation."""
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tests.test_auto_follow_v1 import morning, prices, row
from tests.test_auto_search_v1 import NOW, markets, plan
from trade_platform.auto_follow_v1 import AutoFollowStoreV1, choose_v1, follow_v1
from trade_platform.auto_search_v1 import AutoSearchV1
from trade_platform.prop_firm_test_v1 import parse_rulebook_v1

PROGRAMS = Path(__file__).resolve().parents[3] / "scripts" / "ftmo_programs.json"


def write(root: Path) -> None:
    book = json.loads(PROGRAMS.read_text(encoding="utf-8"))[0]
    rules = parse_rulebook_v1(book["rules"], book["source"], reader="e2e", today=date(2026, 12, 24))
    search = AutoSearchV1(plan(), markets(), root, rulebooks=[rules], days=20, details=1)
    for _ in range(2):
        search.round(lambda: NOW)
    store = AutoFollowStoreV1(root)
    choose_v1(store, plan(), [row()], morning(2027, 1, 5))
    choose_v1(store, plan(), [row(stop="8", line=(3.0, 0.1, 2.0, 0.2))], morning(2027, 2, 27))
    follow_v1(store, prices(date(2027, 2, 27)), morning(2027, 2, 27))
