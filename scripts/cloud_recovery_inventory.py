"""Inventory backup candidates in an authorized POSIX directory without reading payloads."""

import argparse
import errno
import json
import os
import stat
from pathlib import Path

BACKUP_SUFFIXES = (".dump", ".backup", ".sql", ".sql.gz", ".parquet", ".ndjson.gz", ".tar.gz")


def _open_root(root: Path, flags: int) -> int:
    """Open every component relative to its verified parent, refusing symlinks."""
    absolute = root.absolute()
    if ".." in absolute.parts:
        raise OSError(errno.EINVAL, "Parent path components are not supported")
    fd = os.open(absolute.anchor, flags)
    try:
        for component in absolute.parts[1:]:
            child_fd = os.open(component, flags, dir_fd=fd)
            os.close(fd)
            fd = child_fd
        return fd
    except OSError:
        os.close(fd)
        raise


def inventory(root: Path) -> dict:
    entries = []
    errors = []

    def record_error(relative: Path, error: OSError) -> None:
        errors.append({
            "path": str(relative),
            "error": errno.errorcode.get(error.errno, type(error).__name__),
        })

    def walk(directory_fd: int, relative: Path, device: int) -> None:
        try:
            with os.scandir(directory_fd) as children:
                for child in children:
                    path = relative / child.name
                    try:
                        info = child.stat(follow_symlinks=False)
                        if stat.S_ISDIR(info.st_mode):
                            scan_directory(directory_fd, path, info, device)
                        elif stat.S_ISREG(info.st_mode) and child.name.lower().endswith(BACKUP_SUFFIXES):
                            entries.append({"relative_path": str(path), "bytes": info.st_size})
                    except OSError as error:
                        record_error(path, error)
        except OSError as error:
            record_error(relative, error)
        except RecursionError:
            record_error(relative, OSError(errno.EOVERFLOW, "Directory nesting exceeds scan capacity"))

    def scan_directory(parent_fd: int, path: Path, observed: os.stat_result, device: int) -> None:
        if observed.st_dev != device:
            raise OSError(errno.EXDEV, "Select this filesystem as a separate inventory root")
        fd = os.open(path.name, flags, dir_fd=parent_fd)
        try:
            actual = os.fstat(fd)
            if not os.path.samestat(observed, actual):
                raise OSError(errno.ESTALE, "Directory changed during inventory")
            walk(fd, path, device)
        finally:
            os.close(fd)

    relative_root = Path(".")
    try:
        if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
            raise OSError(errno.ENOTSUP, "No supported symlink-safe directory traversal")
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = _open_root(root, flags)
        try:
            walk(fd, relative_root, os.fstat(fd).st_dev)
        finally:
            os.close(fd)
    except OSError as error:
        record_error(relative_root, error)

    return {
        "classification": "UNVERIFIED_CANDIDATES",
        "status": "INCOMPLETE" if errors else "COMPLETE",
        "candidates": sorted(entries, key=lambda entry: entry["relative_path"]),
        "errors": sorted(errors, key=lambda error: (error["path"], error["error"])),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Narrow local backup or archive directory")
    result = inventory(parser.parse_args().directory)
    print(json.dumps(result, indent=2))
    return int(result["status"] == "INCOMPLETE")


if __name__ == "__main__":
    raise SystemExit(main())
