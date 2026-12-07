OCI private terminal bundle -- REVIEW DRAFT. Nothing here has been run on OCI.
Research/read-only Lite stack (Postgres 16 + Lite API + dashboard). No live trading,
no broker, no provider credentials. Single owner, private access only.

Memory/CPU caps (compose.yml): postgres 1024m/0.75, api 1024m/0.75,
dashboard 768m/0.5 = 2.75 GiB, 2.0 CPU limits, against 12 GB / 2 OCPU A1.
Only the dashboard (127.0.0.1:3000) and API (127.0.0.1:8000) are published, both
loopback. Postgres is not published.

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
    TRADE_PLATFORM_API_BASE_URL=https://<host>.<tailnet>.ts.net:8443
  Secure cookie: web/app/api/auth/login/route.ts sets Secure when the request URL
  is https or X-Forwarded-Proto is https; tailscale serve supplies the latter.
  Verify in the browser that dashboard_session carries Secure after login.
  The dashboard rejects non-https API URLs except localhost/127.0.0.1
  (web/app/dashboard-config.ts), so http://api:8000 will not work; hence the
  HTTPS API URL above.

OWNER STEPS (in order)
 1. Provision A1.Flex (2 OCPU/12 GB, aarch64) yourself; install Docker + compose
    plugin and Tailscale; join the tailnet.
 2. Check base images support arm64 (see NOT VERIFIED).
 3. Create /etc/trade-terminal/ and the three env files above (chmod 600).
 4. Create the lite_reader role and load the Lite research subset into the
    tt_research volume and the database. This bundle does not do that; follow
    docs/LITE_HOSTED_READINESS.md and the Lite qualification scripts.
 5. python3 deploy/oci/terminal/preflight.py   (must exit 0)
 6. docker compose -f deploy/oci/terminal/compose.yml build
 7. docker compose -f deploy/oci/terminal/compose.yml up -d
 8. docker compose -f deploy/oci/terminal/compose.yml ps   (all healthy)
 9. tailscale serve --bg --https=443 http://127.0.0.1:3000
    tailscale serve --bg --https=8443 http://127.0.0.1:8000
    (check flag syntax against `tailscale serve --help` for your version)
10. From another tailnet device open https://<host>.<tailnet>.ts.net and log in.
    Confirm the dashboard container can resolve and reach the API HTTPS URL;
    if container DNS cannot resolve the tailnet name, this path needs rework.

NOT VERIFIED
 - arm64 digests of the pinned base images (python:3.12.14-slim-bookworm, node:22-alpine)
   and of postgres:16-alpine. Check each:
     docker buildx imagetools inspect <ref>
   and confirm a linux/arm64 entry. Also the pinned Debian package versions in
   Dockerfile.lite still resolve on arm64.
 - read_only rootfs plus tmpfs set: Next.js, Postgres and uvicorn startup under it.
 - Postgres capability set (cap_add) is sufficient for the alpine entrypoint.
 - Container reachability of the tailnet HTTPS API URL (step 10).
 - Memory caps are sized by estimate, not measured.
 - Backups/restore of tt_pgdata are not configured here.
