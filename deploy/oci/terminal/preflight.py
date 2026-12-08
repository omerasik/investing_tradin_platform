#!/usr/bin/env python3
"""Preflight for deploy/oci/terminal. Stdlib only; read-only; makes no network call.

Exits non-zero (refuses) when any published port is not loopback, MemAvailable is
below 2 GiB, a secrets env file is missing or accessible to group/other, or the
host is not aarch64. It does not claim the deployment is ready.

Check mode: `preflight.py --check-pins` only prints (never executes) a
`docker buildx imagetools inspect <ref>` command for every image reference in
compose.yml and the Dockerfiles that lacks an @sha256:<64 hex> digest. Run the
printed commands yourself and confirm a linux/arm64 entry. Exit 0 when all are pinned,
1 when any is unpinned.

Static checks (no Docker daemon needed; part of the default run): shared-netns port
publishing, writable-path coverage under read_only (`compose_runtime_problems`, needs
PyYAML or refuses) and the dashboard session-cookie source guard
(`cookie_source_problems`).

Cookie probe: `preflight.py --check-cookie <https-origin> <file|->` reads the
`Set-Cookie` header lines a login response returned (e.g. from `curl -si`) and refuses
unless the origin is https and `dashboard_session` carries Secure, HttpOnly and
SameSite. An origin whose scheme cannot be determined is refused (fail closed).
"""

from __future__ import annotations

import platform
import re
import stat
import sys
from pathlib import Path
from urllib.parse import urlsplit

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


_IMAGE_LINE = re.compile(r"^\s*(?:image:|FROM)\s+(\S+)", re.IGNORECASE)
_DIGEST_REF = re.compile(r"@sha256:[0-9a-f]{64}$")


def unpinned_images(text: str, local_images: frozenset[str] = frozenset()) -> list[str]:
    """Image references without a sha256 digest (build-stage aliases and local tags skipped)."""
    stages = {m.group(1) for m in re.finditer(r"\bAS\s+(\S+)", text, re.IGNORECASE)}
    refs: list[str] = []
    for line in text.splitlines():
        match = _IMAGE_LINE.match(line)
        if match is None:
            continue
        ref = match.group(1).strip("\"'")
        if ref in stages or ref in local_images or _DIGEST_REF.search(ref):
            continue
        refs.append(ref)
    return refs


# ---- shared netns / read-only runtime coverage (static; no Docker daemon) ----

_PGDATA = "/var/lib/postgresql/data"
_POSTGRES_CAPS = frozenset({"CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID"})


def _tmpfs_entries(service: dict) -> dict[str, str]:
    result: dict[str, str] = {}
    raw = service.get("tmpfs", [])
    for item in [raw] if isinstance(raw, str) else raw:
        path, _, opts = str(item).partition(":")
        result[path.rstrip("/") or "/"] = opts
    return result


def _dockerfile_facts(text: str) -> dict[str, object]:
    expose = {int(m) for line in re.findall(r"^\s*EXPOSE\s+(.+)$", text, re.MULTILINE) for m in re.findall(r"(\d+)", line)}
    workdirs = re.findall(r"^\s*WORKDIR\s+(\S+)", text, re.MULTILINE)
    users = re.findall(r"^\s*USER\s+(\S+)", text, re.MULTILINE)
    cmds = re.findall(r"^\s*CMD\s+(.+)$", text, re.MULTILINE)
    cmd = re.sub(r"[\[\]\"',]", " ", cmds[-1]) if cmds else ""
    return {
        "expose": expose,
        "workdir": workdirs[-1] if workdirs else "/",
        "user": users[-1] if users else "root",
        "next_start": bool(re.search(r"\bnext\s+start\b|/next\s+start\b", cmd)),
        "uvicorn": "uvicorn" in cmd,
    }


def compose_runtime_problems(services: dict, dockerfiles: dict[str, str]) -> list[str]:
    """Gaps in shared-netns publishing and in read-only-root writable-path coverage.

    `services` is the parsed compose `services` mapping; `dockerfiles` maps a service
    name to the text of the Dockerfile it builds (absent for image-only services).
    """
    problems: list[str] = []
    for name, svc in services.items():
        facts = _dockerfile_facts(dockerfiles.get(name, ""))
        mode = str(svc.get("network_mode", ""))
        if mode.startswith("service:"):
            owner = mode.split(":", 1)[1]
            if owner not in services:
                problems.append(f"{name}: network_mode names unknown service {owner!r}")
            else:
                for key in ("ports", "networks", "hostname", "dns", "extra_hosts", "links"):
                    if key in svc:
                        problems.append(f"{name}: {key} is not allowed with network_mode service:{owner}")
                published = {str(p).rsplit(":", 1)[-1].split("/")[0] for p in services[owner].get("ports", [])}
                for port in sorted(facts["expose"]):  # type: ignore[arg-type]
                    if str(port) not in published:
                        problems.append(f"{owner}: must publish {name}'s port {port} (shared netns)")
                depends = svc.get("depends_on", {})
                if owner not in (depends if isinstance(depends, (list, dict)) else []):
                    problems.append(f"{name}: must depend_on {owner} (it owns the network namespace)")
        if not svc.get("read_only"):
            continue
        tmpfs = _tmpfs_entries(svc)
        if "/tmp" not in tmpfs:  # nosec B108 - compose path string, not a temp file
            problems.append(f"{name}: read_only without a /tmp tmpfs")
        for path, opts in tmpfs.items():
            match = re.search(r"mode=(\d+)", opts)
            if match and facts["user"] not in ("root", "0") and not int(match.group(1), 8) & 0o002:
                problems.append(f"{name}: tmpfs {path} mode {match.group(1)} not writable by non-root user")
        if facts["next_start"]:
            cache = str(facts["workdir"]).rstrip("/") + "/.next/cache"
            if cache not in tmpfs:
                problems.append(f"{name}: next start needs a tmpfs at {cache}")
        if str(svc.get("image", "")).startswith("postgres:"):
            if "/var/run/postgresql" not in tmpfs:
                problems.append(f"{name}: postgres read_only needs a tmpfs at /var/run/postgresql")
            mounts = [str(v) for v in svc.get("volumes", [])]
            if not any(v.startswith("tt_pgdata:" + _PGDATA) and not v.endswith(":ro") for v in mounts):
                problems.append(f"{name}: {_PGDATA} must be a writable named volume")
            missing = _POSTGRES_CAPS - {str(c) for c in svc.get("cap_add", [])}
            if missing:
                problems.append(f"{name}: postgres entrypoint caps missing: {sorted(missing)}")
    return problems


def _load_compose_for_runtime(compose: Path, root: Path) -> tuple[dict, dict[str, str]]:
    import yaml  # PyYAML; absent -> ImportError handled by the caller (refuse)

    services = yaml.safe_load(compose.read_text(encoding="utf-8"))["services"]
    dockerfiles: dict[str, str] = {}
    for name, svc in services.items():
        build = svc.get("build")
        if isinstance(build, dict):
            path = (compose.parent / build.get("context", ".") / build.get("dockerfile", "Dockerfile")).resolve()
            dockerfiles[name] = path.read_text(encoding="utf-8")
    del root
    return services, dockerfiles


# ---- Secure session cookie behind Tailscale Serve ----

COOKIE_NAME = "dashboard_session"


def cookie_source_problems(route_ts: str, session_ts: str, security_ts: str) -> list[str]:
    """Static guard: the login route must take Secure from resolveCookieSecurity (which honours
    https / X-Forwarded-Proto and refuses non-loopback plain http), pass it to
    getSessionCookieOptions, and session.ts must apply it unconditionally."""
    problems: list[str] = []
    if "resolveCookieSecurity(" not in route_ts:
        problems.append("login route no longer derives Secure via resolveCookieSecurity")
    if not re.search(r'request\.headers\.get\("x-forwarded-proto"\)', route_ts):
        problems.append("login route no longer passes X-Forwarded-Proto to the cookie decision")
    if len(re.findall(r"getSessionCookieOptions\(security\.secure\)", route_ts)) != 1:
        problems.append("login route must pass the resolved Secure flag to getSessionCookieOptions")
    if not re.search(r"security\.ok", route_ts):
        problems.append("login route no longer refuses when the cookie scheme is undeterminable")
    if 'proto === "https"' not in security_ts or 'startsWith("https://")' not in security_ts:
        problems.append("cookie-security no longer treats https URL / X-Forwarded-Proto as Secure")
    if re.search(r"secure\s*:\s*(false|0)\b", route_ts + session_ts):
        problems.append("a session cookie is hard-coded with secure: false")
    if not re.search(r"export function getSessionCookieOptions\(secure[^)]*\)[^}]*\bsecure,\s*\n", session_ts, re.DOTALL):
        problems.append("getSessionCookieOptions no longer applies its secure argument")
    return problems


def forwarded_scheme_is_https(request_url: str, forwarded_proto: str | None) -> bool:
    """Mirror of the login route: Secure iff the URL or X-Forwarded-Proto says https."""
    return request_url.startswith("https://") or forwarded_proto == "https"


def cookie_probe_problems(origin: str, set_cookie_lines: list[str]) -> list[str]:
    """Judge a captured login response: https origin required (fail closed otherwise)."""
    scheme = urlsplit(origin).scheme.lower() if origin else ""
    if scheme != "https":
        return [f"origin scheme {scheme!r} is not https or cannot be determined: refusing"]
    cookies = [ln.split(":", 1)[1].strip() for ln in set_cookie_lines if ln.lower().startswith("set-cookie:")]
    cookies += [ln.strip() for ln in set_cookie_lines if not ln.lower().startswith("set-cookie:") and "=" in ln]
    mine = [c for c in cookies if c.startswith(COOKIE_NAME + "=")]
    if len(mine) != 1:
        return [f"expected exactly one {COOKIE_NAME} Set-Cookie, saw {len(mine)}"]
    attrs = {part.strip().lower().split("=")[0] for part in mine[0].split(";")[1:]}
    return [f"{COOKIE_NAME} lacks {need}" for need in ("secure", "httponly", "samesite") if need not in attrs]


def check_cookie_main(origin: str, source: str) -> int:
    try:
        text = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"REFUSE: cannot read headers: {exc}", file=sys.stderr)
        return 1
    problems = cookie_probe_problems(origin, text.splitlines())
    for problem in problems:
        print(f"REFUSE: {problem}", file=sys.stderr)
    if not problems:
        print(f"{COOKIE_NAME} carries Secure/HttpOnly/SameSite for {origin} (single observation, not a readiness claim)")
    return 1 if problems else 0


def check_pins_main() -> int:
    root = Path(__file__).resolve().parents[3]
    files = (Path(__file__).with_name("compose.yml"), root / "web" / "Dockerfile", root / "Dockerfile.lite")
    unpinned: list[str] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            print(f"cannot read {path}: {exc}", file=sys.stderr)
            return 1
        local = frozenset(re.findall(r"^\s*image:\s*(trade-terminal-\S+)", text, re.MULTILINE))
        for ref in unpinned_images(text, local):
            unpinned.append(ref)
            print(f"docker buildx imagetools inspect {ref}   # {path.name}")
    if not unpinned:
        print("all images are digest-pinned")
    return 1 if unpinned else 0


def main() -> int:
    problems: list[str] = []
    compose = Path(__file__).with_name("compose.yml")
    try:
        problems += published_port_problems(compose.read_text(encoding="utf-8"))
    except OSError as exc:
        problems.append(f"cannot read compose.yml: {exc}")
    root = Path(__file__).resolve().parents[3]
    try:
        services, dockerfiles = _load_compose_for_runtime(compose, root)
        problems += compose_runtime_problems(services, dockerfiles)
    except ImportError:
        problems.append("PyYAML missing: cannot run compose runtime checks (apt install python3-yaml)")
    except (OSError, KeyError, ValueError) as exc:
        problems.append(f"compose runtime checks could not run: {type(exc).__name__}")
    try:
        problems += cookie_source_problems(
            (root / "web/app/api/auth/login/route.ts").read_text(encoding="utf-8"),
            (root / "web/app/session.ts").read_text(encoding="utf-8"),
            (root / "web/app/lib/cookie-security.ts").read_text(encoding="utf-8"),
        )
    except OSError as exc:
        problems.append(f"cannot read dashboard cookie sources: {exc}")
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
    _args = sys.argv[1:]
    if "--check-cookie" in _args:
        _rest = [a for a in _args if a != "--check-cookie"]
        raise SystemExit(check_cookie_main(*_rest) if len(_rest) == 2 else 2)
    raise SystemExit(check_pins_main() if "--check-pins" in _args else main())
