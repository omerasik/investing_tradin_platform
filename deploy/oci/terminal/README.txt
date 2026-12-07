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
  Verify in the browser that dashboard_session carries Secure after login.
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

NOT VERIFIED
 - Debian package pins in Dockerfile.lite still resolving on arm64: UNVERIFIED.
 - read_only rootfs plus tmpfs set: Next.js, Postgres and uvicorn startup under it.
 - Postgres capability set (cap_add) is sufficient for the alpine entrypoint.
 - Tailscale sending X-Forwarded-Proto=https (Secure cookie); network_mode service:api
   behaviour with healthcheck ordering.
 - Memory caps are sized by estimate, not measured.
 - Backups/restore of tt_pgdata are not configured here.
