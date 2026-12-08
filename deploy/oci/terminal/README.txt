OCI private terminal bundle -- REVIEW DRAFT. Nothing here has been run on OCI.
Research/read-only Lite stack (Postgres 16 + Lite API + dashboard). No live trading,
no broker, no provider credentials. Single owner, private access only.

Memory/CPU caps (compose.yml): postgres 1024m/0.75, api 1024m/0.75,
dashboard 768m/0.5 = 2.75 GiB, 2.0 CPU limits, against 12 GB / 2 OCPU A1.
Only the dashboard (127.0.0.1:3000) and API (127.0.0.1:8000) are published, both
loopback (both on the api service; the dashboard shares its network namespace). Postgres is not published.

RECOMMENDED ACCESS PATH: Tailscale Serve (private tailnet HTTPS, no public port,
no cost on the Personal plan). Keep the OCI security list closed to inbound except
what the owner already allows (SSH). Do NOT use Tailscale Funnel.

ENV FILES (owner creates; none exist in the repo; chmod 600, owner root)
  /etc/trade-terminal/postgres.env
    POSTGRES_DB=trade_terminal_lite
    POSTGRES_USER=lite_owner
    POSTGRES_PASSWORD=<long random>
  /etc/trade-terminal/api.env
    TRADE_PLATFORM_LITE=1
    LITE_READ_DSN=<libpq DSN: user lite_reader, dbname trade_terminal_lite, host postgres>
    LITE_RESEARCH_ROOT=/research
    TRADE_PLATFORM_OPERATOR_TOKEN=<long random>
  /etc/trade-terminal/dashboard.env
    TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN=<long random, the login credential>
    TRADE_PLATFORM_SESSION_SECRET=<long random, separate from the view token>
    TRADE_PLATFORM_API_BASE_URL=http://127.0.0.1:8000
  Secure cookie: web/app/api/auth/login/route.ts sets Secure when the request URL
  is https or X-Forwarded-Proto is https; tailscale serve supplies the latter.
  preflight.py (default run) fails if that derivation is weakened in the sources.
  After login, capture the response headers and run
    curl -si -d "credential=<token>" https://<host>.<tailnet>.ts.net/api/auth/login \
      | python3 deploy/oci/terminal/preflight.py --check-cookie https://<host>.<tailnet>.ts.net -
  It refuses unless dashboard_session has Secure, HttpOnly and SameSite; an origin
  whose scheme is not https (or cannot be determined) is refused, never assumed.
  KNOWN GAP (not changed here; web/ is outside this bundle's scope): if neither an
  https URL nor X-Forwarded-Proto reaches the route, the route silently issues a
  non-Secure cookie. Behind tailscale serve the header is present (see COOKIE EVIDENCE),
  so the --check-cookie probe above is the guard until the route itself fails closed.
  The dashboard rejects non-https API URLs except localhost/127.0.0.1
  (web/app/dashboard-config.ts). It shares the api network namespace
  (network_mode: service:api), so 127.0.0.1:8000 is the API. Only the dashboard
  server calls the API; the browser never does, so the API is not exposed on the tailnet.

OWNER STEPS (in order)
 1. Provision A1.Flex (2 OCPU/12 GB, aarch64) yourself; install Docker + compose
    plugin and Tailscale; join the tailnet.
 2. Re-check base images support arm64 if you wish (see IMAGE PINS below); to list
    commands for any unpinned image run: python3 deploy/oci/terminal/preflight.py --check-pins
 3. Create /etc/trade-terminal/ and the three env files above (chmod 600).
 4. Create the lite_reader role and load the Lite research subset into the
    tt_research volume and the database. This bundle does not do that; follow
    docs/LITE_HOSTED_READINESS.md and the Lite qualification scripts.
 5. python3 deploy/oci/terminal/preflight.py   (must exit 0)
 6. docker compose -f deploy/oci/terminal/compose.yml build
 7. docker compose -f deploy/oci/terminal/compose.yml up -d
 8. docker compose -f deploy/oci/terminal/compose.yml ps   (all healthy)
 9. tailscale serve --bg --https=443 http://127.0.0.1:3000
    (single origin; check flag syntax against `tailscale serve --help` for your version)
10. From another tailnet device open https://<host>.<tailnet>.ts.net and log in.
    After any api restart/recreate run `up -d` again so dashboard re-joins its netns.

COOKIE EVIDENCE (read 2026-12-08)
  tailscale.com/kb was unreachable from the review sandbox (proxy 403), so the vendor
  KB pages were NOT read. Read instead: tailscale/tailscale ipn/ipnlocal/serve.go (main),
  addProxyForwardedHeaders: it sets X-Forwarded-Host = r.In.Host, sets
  X-Forwarded-Proto = "https" only `if r.In.TLS != nil`, and X-Forwarded-For. Serve
  https handlers terminate TLS, so the header is expected; this is source reading, not a
  live observation. Next 16 sees request.url as http://<bind>:3000, so the header is
  what turns Secure on. session.ts getSessionCookieOptions(secure) is also exercised
  under node in tests (true -> Secure, false/default -> not).

STATIC RUNTIME CHECKS (preflight.py default run; tests/test_oci_terminal_deployment.py)
  - dashboard network_mode service:api: api must publish 3000 (from the Dockerfile
    EXPOSE), dashboard must have no ports/networks and depend_on api.
  - read_only coverage: /tmp tmpfs on every service; /app/.next/cache for `next start`
    (WORKDIR /app); /var/run/postgresql tmpfs, writable tt_pgdata and the CHOWN,
    DAC_OVERRIDE, FOWNER, SETGID, SETUID caps for the postgres alpine entrypoint.
    No compose defect was found; compose.yml is unchanged. These are static checks
    against the Dockerfiles; no container was started (no Docker daemon here).

IMAGE PINS (checked 2026-12-07 22:37Z by curl of the registry HTTP API; Docker Hub
returned 429, so mirror.gcr.io/v2/library/<img>/manifests/<ref> was used; sha256 of the
returned index body equals its digest, and a linux/arm64 entry was seen in each index)
  VERIFIED  python:3.12.14-slim-bookworm@sha256:a116514e...78134  arm64/v8 fa161ca9d626b475...
  VERIFIED  node:22-alpine@sha256:c610fcdfb1d5b4740dd70c284ed3cb16bb857e0f7166196e36a5501df7a3aa32
            arm64/v8 manifest sha256:1ef15d33d74602021f35ec64a4e72f4a21e2cfa68ebecd125fbe0c44af8f604a
            (the 22-alpine tag has since moved to 4e5e4d77...; the pin is intentionally kept)
  VERIFIED  postgres:16-alpine@sha256:f2f98726820d0342055351c6e9d36e705f5bfffb3dd53ff556325114b08afb6d
            arm64/v8 manifest sha256:ddc1c45d23db...
  Verified means the arm64 platform exists in the index; it does not mean a boot was tested.
  public.ecr.aws returned 401 DENIED for these anonymous requests (not used).

ARM64 RE-CHECK (2026-12-08, curl via mirror.gcr.io; body sha256 == pinned digest for all
three; each index has a linux/arm64 entry)
  VERIFIED  python  index a116514e... -> arm64 manifest fa161ca9d626b475...
  VERIFIED  node    index c610fcdf... -> arm64 manifest 1ef15d33d74602021f35ec64a4e72f4a21e2cfa68ebecd125fbe0c44af8f604a
  VERIFIED  postgres index f2f98726... -> arm64 manifest ddc1c45d23db7f0702f5a2727e28f24cbb75746f625c8c5083a190e50cf01740
  ghcr.io, public.ecr.aws and registry-1.docker.io answered 401 (anonymous token not
  attempted; none of the pins live there); quay.io was unreachable. Not needed.

BACKUP / RESTORE STATUS
  The tt_pgdata Postgres is not published, so deploy/oci/postgres_backup.py (host
  pg_dump) cannot reach it as shipped; a backup of it needs `docker compose exec -T
  postgres pg_dump ...` piped to age. It is a reloadable research subset, so rebuilding
  from the Lite load steps is the fallback. restore_rehearsal.py (this directory) rehearses
  pg_dump -> age -> age -d -> pg_restore into an empty restore_drill_* database and compares
  per-table row fingerprints; it ran against a real ephemeral Postgres 16 in
  tests/test_oci_terminal_restore_rehearsal.py. Its receipt always has
  restore_verified:false. An artifact is RESTORE_VERIFIED only after that exact object is
  downloaded and restored on another host; UPLOADED never implies it.

NOT VERIFIED
 - UNVERIFIED Debian package pins in Dockerfile.lite (libpcre2-8-0=10.42-1+deb12u2,
   perl-base=5.36.0-7+deb12u4, libssl3/openssl=3.0.22-1~deb12u2) existing for arm64:
   deb.debian.org, security.debian.org, snapshot.debian.org and packages.debian.org were
   all unreachable (proxy), so no arm64 Packages metadata was read. A stale pin fails the
   image build loudly on the host; it cannot silently pass.
 - UNVERIFIED actual startup of Next.js, Postgres and uvicorn under read_only (static
   coverage only, see above); duckdb/pyarrow temp or HOME writes in the Lite API.
 - UNVERIFIED that the vendor docs agree with serve.go; UNVERIFIED live Secure cookie
   behind tailscale serve until --check-cookie passes on the host.
 - Postgres capability set verified only against the entrypoint's known needs, not booted.
 - Memory caps are sized by estimate, not measured.
 - Backups of tt_pgdata are not configured; RESTORE_VERIFIED: none (nothing uploaded).
