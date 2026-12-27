"""Keep the evidence of research, check it, move it to another machine and bring it back (``research_evidence_v1``, A-1).

    python scripts/research_evidence.py collect --vault DIR --folder auto-search ~/.trade_platform/my-terminal/auto-search \\
        --folder registry ~/.trade_platform/research-registry.sqlite [--known-unavailable]
    python scripts/research_evidence.py verify --vault DIR
    python scripts/research_evidence.py export --vault DIR --bundle HASH --to evidence.zip
    python scripts/research_evidence.py import --vault DIR --from evidence.zip
    python scripts/research_evidence.py restore --vault DIR --bundle HASH --folder auto-search DIR --folder registry DIR ...
    (restore takes folders: a file collected on its own, such as the register, goes back into the folder given for its label)
    python scripts/research_evidence.py status --vault DIR [--registry FILE]
    python scripts/research_evidence.py catalogue --vault DIR

Nothing is deleted and nothing that exists is written over, also not by an export. Price files are never kept: their licences allow personal research,
not passing them on. An exported file holds research results that are yours: keep it private. The reports are RESEARCH_ONLY.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from trade_platform.research_evidence_v1 import (
    KNOWN_UNAVAILABLE_V1,
    EvidenceError,
    bundles_v1,
    catalogue_v1,
    collect_v1,
    export_bundle_v1,
    import_bundle_v1,
    restore_bundle_v1,
    summary_v1,
    verify_v1,
)
from trade_platform.research_registry_v1 import ResearchRegistryV1


def _bundle(vault: Path, wanted: str | None) -> dict:
    found = [one for one in bundles_v1(vault) if not one.get("damaged") and (wanted is None or one["bundle_hash"].startswith(wanted))]
    if wanted is None and found:
        return found[-1]
    if len(found) != 1:
        raise SystemExit(f"No single bundle in {vault} begins with {wanted!r}.")
    return found[0]


def registry_status_v1(path: Path) -> dict:
    """What the register says: uses by purpose and engine, reservations, conflicts, and since when it knows every use."""
    registry = ResearchRegistryV1(path, now=datetime.now(UTC))
    uses = registry.uses()
    by: dict[str, int] = {}
    for row in uses:
        key = f"{row['kind']} {row['purpose']}"
        by[key] = by.get(key, 0) + 1
    return {"complete_since": registry.complete_since.isoformat(), "uses": len(uses), "by_engine_and_purpose": dict(sorted(by.items())),
            "experiments": len({row["experiment"] for row in uses}), "evaluations_counted": sum(row["evaluations"] or 0 for row in uses),
            "reservations": registry.reservations(), "conflicts": len(registry.conflicts())}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    parts = {name: commands.add_parser(name) for name in ("collect", "verify", "export", "import", "restore", "status", "catalogue")}
    for part in parts.values():
        part.add_argument("--vault", type=Path, required=True)
    for name in ("collect", "restore"):
        parts[name].add_argument("--folder", nargs=2, action="append", required=True, metavar=("LABEL", "PATH"))
    parts["collect"].add_argument("--known-unavailable", action="store_true", help="name the evidence the roadmap knows to be elsewhere")
    for name in ("export", "restore"):
        parts[name].add_argument("--bundle", help="the beginning of its hash; the newest if left out")
    parts["export"].add_argument("--to", type=Path, required=True)
    parts["import"].add_argument("--from", dest="source", type=Path, required=True)
    parts["status"].add_argument("--registry", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "collect":
            bundle = collect_v1(args.vault, {label: Path(path).expanduser() for label, path in args.folder}, now=datetime.now(UTC),
                                unavailable=KNOWN_UNAVAILABLE_V1 if args.known_unavailable else ())
            out = {"bundle_hash": bundle["bundle_hash"], "files": len(bundle["items"]), "left_out": bundle["left_out"], "unavailable": bundle["unavailable"]}
        elif args.command == "verify":
            out = {"bundles": [verify_v1(args.vault, bundle) for bundle in bundles_v1(args.vault) if not bundle.get("damaged")],
                   "damaged_bundles": [one["bundle_hash"] for one in bundles_v1(args.vault) if one.get("damaged")]}
        elif args.command == "export":
            out = export_bundle_v1(args.vault, _bundle(args.vault, args.bundle), args.to)
        elif args.command == "import":
            out = import_bundle_v1(args.vault, args.source)
        elif args.command == "restore":
            out = restore_bundle_v1(args.vault, _bundle(args.vault, args.bundle), {label: Path(path).expanduser() for label, path in args.folder})
        elif args.command == "catalogue":
            out = {"experiments": catalogue_v1(args.vault)}
        else:
            out = {"vault": summary_v1(args.vault), **({"registry": registry_status_v1(args.registry)} if args.registry else {})}
    except EvidenceError as error:
        raise SystemExit(f"Refused: {error.code}") from error
    except (KeyError, TypeError, ValueError, OSError) as error:  # a file or folder that is not what it should be: said, not a traceback
        raise SystemExit(f"Refused: {type(error).__name__}: {error}") from error
    print(json.dumps({"authority": "RESEARCH_ONLY", **out}, indent=1, sort_keys=True))
    complete = all(one["complete"] for one in out.get("bundles", [])) and not out.get("damaged_bundles")
    return 0 if args.command != "verify" or complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
