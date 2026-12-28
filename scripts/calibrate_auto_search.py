"""Measure the false alarms of the whole automatic search on invented markets, and the planted edges it finds (A-11).

    python scripts/calibrate_auto_search.py run --stage development --out calibration-development.jsonl --workers 4
    python scripts/calibrate_auto_search.py block --stage development
    python scripts/calibrate_auto_search.py summary --stage development --out calibration-development.jsonl

``trade_platform.auto_search_calibration_v1`` says what is measured. The protocol is ``scripts/auto_search_calibration_v3.json``
(``--protocol scripts/auto_search_calibration.json`` for the first one); its
hash is written at the top of every result file, and a file of another protocol is refused. A run that was stopped goes on where
it was. Nothing here reads a real price, opens a window or places an order.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from trade_platform.auto_search_calibration_v1 import (
    block_test_v1,
    header_v1,
    load_protocol_v1,
    read_results_v1,
    run_one_v1,
    summary_v1,
    tasks_v1,
)

#: The protocol of the corrected confirmation (v2). The first one (v1, hash 23059b34...) stays as it was frozen, with its results.
PROTOCOL = Path(__file__).with_name("auto_search_calibration_v3.json")


def _one(path: Path, task: tuple[str, str, int]) -> dict:
    protocol, _ = load_protocol_v1(path)
    return run_one_v1(protocol, *task)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("run", "block", "summary"))
    parser.add_argument("--stage", choices=("development", "acceptance"), required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--protocol", type=Path, default=PROTOCOL)
    args = parser.parse_args(argv)
    protocol, protocol_hash = load_protocol_v1(args.protocol)

    if args.command == "block":
        if "block_test" not in protocol:
            parser.error("this protocol has no block test; the first one (auto_search_calibration.json) has")
        terms = protocol["block_test"]
        rows = [block_test_v1(kind, sets=terms["sets"][args.stage], bars=terms["bars"], blocks=terms["blocks"], draws=terms["draws"],
                              seed=terms["seed"][args.stage] + number) for number, kind in enumerate(terms["kinds"])]
        bound = float(protocol["acceptance"]["upper_interval_at_most"])
        print(json.dumps({"protocol_hash": protocol_hash, "stage": args.stage, "kinds": rows,
                          "studentized_accepted": all(row["studentized"]["interval"][1] <= bound for row in rows)}, indent=2))
        return 0
    if args.out is None:
        parser.error("--out is needed")
    done = read_results_v1(args.out, protocol_hash)
    if args.command == "summary":
        print(json.dumps({"protocol_hash": protocol_hash, **summary_v1(protocol, done, args.stage)}, indent=2))
        return 0
    seen = {(row["stage"], row["kind"], row["index"]) for row in done}
    todo = [task for task in tasks_v1(protocol, args.stage) if task not in seen]
    if not args.out.exists():
        args.out.write_text(json.dumps(header_v1(protocol_hash)) + "\n", encoding="utf-8")
    with args.out.open("a", encoding="utf-8") as out, ProcessPoolExecutor(max_workers=args.workers) as pool:
        for future in as_completed([pool.submit(_one, args.protocol, task) for task in todo]):
            out.write(json.dumps(future.result(), sort_keys=True) + "\n")
            out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
