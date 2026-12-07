#!/usr/bin/env python3
"""Preflight for deploy/oci/terminal. Stdlib only; read-only; makes no network call.

Exits non-zero (refuses) when any published port is not loopback, MemAvailable is
below 2 GiB, a secrets env file is missing or accessible to group/other, or the
host is not aarch64. It does not claim the deployment is ready.
"""

from __future__ import annotations

import platform
import re
import stat
import sys
from pathlib import Path

MIN_MEM_AVAILABLE_KIB = 2 * 1024 * 1024
SECRET_FILES = (
    "/etc/trade-terminal/postgres.env",
    "/etc/trade-terminal/api.env",
    "/etc/trade-terminal/dashboard.env",
)
_PORT_ITEM = re.compile(r"^\s*-\s*[\"']?([^\"'\s]+)[\"']?\s*$")


def published_port_problems(compose_text: str) -> list[str]:
    """Line-based scan of `ports:` lists; every entry needs a 127.0.0.1 host IP."""
    problems: list[str] = []
    in_ports = False
    ports_indent = 0
    for line in compose_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if in_ports and indent <= ports_indent and not stripped.startswith("-"):
            in_ports = False
        if stripped == "ports:":
            in_ports, ports_indent = True, indent
            continue
        if in_ports:
            match = _PORT_ITEM.match(line)
            if match is None:
                problems.append(f"unparsed port entry: {stripped}")
            elif not match.group(1).startswith("127.0.0.1:"):
                problems.append(f"non-loopback published port: {match.group(1)}")
    return problems


def mem_available_kib(meminfo: str) -> int | None:
    match = re.search(r"^MemAvailable:\s+(\d+)\s+kB", meminfo, re.MULTILINE)
    return int(match.group(1)) if match else None


def secret_file_problems(paths: tuple[str, ...] = SECRET_FILES) -> list[str]:
    problems: list[str] = []
    for name in paths:
        path = Path(name)
        try:
            mode = path.stat().st_mode
        except OSError:
            problems.append(f"missing secrets file: {name}")
            continue
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            problems.append(f"secrets file accessible to group/other: {name}")
    return problems


def main() -> int:
    problems: list[str] = []
    compose = Path(__file__).with_name("compose.yml")
    try:
        problems += published_port_problems(compose.read_text(encoding="utf-8"))
    except OSError as exc:
        problems.append(f"cannot read compose.yml: {exc}")
    try:
        available = mem_available_kib(Path("/proc/meminfo").read_text(encoding="utf-8"))
    except OSError:
        available = None
    if available is None:
        problems.append("MemAvailable unreadable")
    elif available < MIN_MEM_AVAILABLE_KIB:
        problems.append(f"MemAvailable {available // 1024} MiB < 2048 MiB")
    problems += secret_file_problems()
    if platform.machine() != "aarch64":
        problems.append(f"host arch {platform.machine()!r} != 'aarch64'")
    for problem in problems:
        print(f"REFUSE: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("preflight checks passed (this is not a readiness claim)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
