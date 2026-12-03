"""List local recovery candidates without reading payloads or contacting providers."""

import argparse
import json
import stat
from pathlib import Path


def inventory(root: Path) -> dict:
    entries = []
    errors = []

    def walk(directory):
        try:
            children = sorted(directory.iterdir())
        except OSError as exc:
            errors.append({"path": str(directory.relative_to(root)), "error": type(exc).__name__})
            return
        for child in children:
            relative = str(child.relative_to(root))
            try:
                info = child.lstat()
            except OSError as exc:
                errors.append({"path": relative, "error": type(exc).__name__})
                continue
            if stat.S_ISLNK(info.st_mode) or child.is_junction():
                continue
            if stat.S_ISDIR(info.st_mode):
                walk(child)
            elif stat.S_ISREG(info.st_mode) and child.name.lower().endswith(
                (".dump", ".backup", ".sql", ".sql.gz", ".parquet", ".ndjson.gz", ".tar.gz")
            ):
                entries.append({"relative_path": relative, "bytes": info.st_size})

    if root.is_symlink() or root.is_junction() or not root.is_dir():
        raise ValueError("Select an existing, non-linked directory")
    walk(root)
    return {"classification": "UNVERIFIED_CANDIDATES", "candidates": entries, "errors": errors}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Narrow local backup or archive directory")
    result = inventory(parser.parse_args().directory)
    print(json.dumps(result, indent=2))
    raise SystemExit(1 if result["errors"] else 0)
