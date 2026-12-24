"""An automatic search over invented markets, made by the real calculation."""
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tests.test_auto_search_v1 import NOW, markets, plan
from trade_platform.auto_search_v1 import AutoSearchV1
from trade_platform.prop_firm_test_v1 import parse_rulebook_v1

PROGRAMS = Path(__file__).resolve().parents[3] / "scripts" / "ftmo_programs.json"


def write(root: Path) -> None:
    book = json.loads(PROGRAMS.read_text(encoding="utf-8"))[0]
    rules = parse_rulebook_v1(book["rules"], book["source"], reader="e2e", today=date(2026, 12, 24))
    search = AutoSearchV1(plan(), markets(), root, rulebooks=[rules], days=20, details=1)
    for _ in range(2):
        search.round(lambda: NOW)
