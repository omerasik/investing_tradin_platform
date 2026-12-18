"""Black-box smoke test of a deployed terminal. Standard library only.

    SMOKE_BASE_URL=https://<service-url> SMOKE_VIEW_TOKEN=<login credential> \
        python3 deploy/cloudrun/smoke.py

The credential is read from the environment, never argv or logs. Only status facts are printed.
"""

from __future__ import annotations

import http.cookiejar
import json
import os
import re
import secrets
import sys
import urllib.error
import urllib.request

BASE = os.environ["SMOKE_BASE_URL"].rstrip("/")
TOKEN = os.environ["SMOKE_VIEW_TOKEN"]
TARGET = "/api/authorities?target=/operator-dashboard/strategy-lab/studies"
# Every dashboard page group and API route handler. Unauthenticated access to any of them,
# and to backend-style paths that must not be reachable through the public port, must fail.
PROTECTED_PAGES = (
    "/", "/audit", "/backtests", "/campaign-summary", "/chart", "/dashboard", "/data-health",
    "/evidence", "/features", "/instruments", "/investments", "/markets", "/news", "/operations",
    "/opportunities", "/paper", "/pit-coverage", "/portfolio", "/regimes", "/risk", "/scorecards",
    "/signals", "/strategies", "/strategy-lab", "/terminal", "/watchlist",
    # Trade Explorer (dynamic segments): ledger and trade detail for a nil-like experiment id.
    "/backtests/00000000-0000-4000-8000-000000000000/trades",
    "/backtests/00000000-0000-4000-8000-000000000000/trades/0",
)
PROTECTED_API = (
    "/api/alerts", "/api/authorities", "/api/data-health", "/api/investments", "/api/operator",
    "/api/research", "/api/risk", "/api/terminal/commands",
    "/health/lite-ready", "/health/ready", "/audit/events", "/operator-dashboard/strategy-lab/studies",
)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(path, *, opener=None, data=None, method=None, headers=None):
    headers = dict(headers or {})
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(BASE + path, data=body, method=method, headers=headers)
    try:
        with (opener or urllib.request.build_opener(_NoRedirect)).open(request, timeout=60) as response:
            return response.status, response.headers, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read().decode("utf-8", "replace")


def main() -> int:
    results: list[tuple[str, bool]] = []

    def check(name: str, condition: bool) -> None:
        results.append((name, bool(condition)))

    check("login_page", call("/login")[0] == 200)
    # Unauthenticated: pages redirect to /login without a body; APIs and backend paths are 401/redirect.
    leaked = []
    for page in PROTECTED_PAGES:
        status, headers, body = call(page)
        if not (status in (301, 302, 303, 307, 308) and headers.get("Location", "").endswith("/login")
                and len(body) < 512):
            leaked.append(page)
    check("pages_unauthenticated_redirect_to_login", not leaked)
    if leaked:
        print("LEAK pages: " + ",".join(leaked))
    leaked = []
    for path in PROTECTED_API:
        for method, data in (("GET", None), ("POST", {})):
            status, _, body = call(path, data=data, method=method)
            if status not in (401, 301, 302, 303, 307, 308) or len(body) > 512:
                leaked.append(f"{method} {path}")
    check("api_unauthenticated_denied", not leaked)
    if leaked:
        print("LEAK api: " + ",".join(leaked))
    check("garbage_bearer_denied", call(TARGET, headers={"Authorization": "Bearer not-the-token"})[0] == 401)
    check("forged_cookie_denied", call(TARGET, headers={"Cookie": "dashboard_session=forged.value"})[0] == 401)
    # Never put the real credential in a URL (request logs). A random decoy proves query-string
    # tokens are not honoured; the real-credential variant runs in CI (web/e2e/auth-flow.spec.ts)
    # against a throwaway token.
    check("query_token_rejected", call(f"{TARGET}&token={secrets.token_hex(24)}")[0] == 401)
    check("authorities_unauthenticated_401", call(TARGET)[0] == 401)
    check("wrong_credential_401", call("/api/auth/login", data={"credential": "incorrect"})[0] == 401)
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), _NoRedirect)
    check("login_ok", call("/api/auth/login", opener=opener, data={"credential": TOKEN})[0] == 200)
    cookie = next(iter(jar), None)
    check("cookie_httponly", cookie is not None and cookie.has_nonstandard_attr("HttpOnly"))
    check("cookie_secure_on_https", BASE.startswith("http://") or (cookie is not None and cookie.secure))
    for page in ("/terminal", "/strategy-lab", "/evidence"):
        status, headers, body = call(page, opener=opener)
        check(f"page{page}", status == 200 and bool(headers.get("Content-Security-Policy"))
              and headers.get("X-Frame-Options") == "DENY" and TOKEN not in body)
    if os.environ.get("SMOKE_EXPECT_SYNTHETIC", "1") == "1":
        check("synthetic_label_visible", "SYNTHETIC DATA" in call("/terminal", opener=opener)[2])
    real_label = os.environ.get("SMOKE_EXPECT_REAL_DATASET", "").strip()
    if real_label:
        check("mixed_evidence_banner", "REAL sealed dataset" in call("/terminal", opener=opener)[2])
        html = call("/chart", opener=opener)[2]
        series = next((m.group(1) for m in re.finditer(r'href="/chart\?series=([0-9a-f]{64})', html)
                       if real_label in html[m.end():m.end() + 400]), None)
        check("real_series_listed", series is not None)
        if series is not None:
            status, _, page = call(f"/chart?series={series}", opener=opener)
            check("real_series_page", status == 200 and "1,440" in page)
            tag = re.search(r'<p\b[^>]*aria-label="Dataset evidence class"[^>]*>', page)
            attrs = dict(re.findall(r'data-([a-z-]+)="([^"]*)"', tag.group(0))) if tag else {}
            check("real_series_identity", attrs.get("manifest-hash") == series
                  and attrs.get("dataset-version") == real_label
                  and re.fullmatch(r"[0-9a-f-]{36}", attrs.get("dataset-version-id", "")) is not None)
            check("real_series_verified_provenance", attrs.get("evidence-class") == "REAL"
                  and "REAL DATA (VERIFIED PROVENANCE)" in page[tag.end():tag.end() + 300] if tag else False)
            check("real_series_not_labelled_synthetic", attrs.get("series-synthetic") == "false"
                  and "SYNTHETIC RESEARCH BARS" not in page[tag.end():tag.end() + 900] if tag else False)
            check("real_series_declares_ceiling", "CLAIM CEILING" in page and "NOT LIVE PRICES" in page)
    # Trade Explorer: an unknown experiment id must render not-found (never a 5xx) on both pages and both
    # authority targets; with SMOKE_EXPERIMENT_ID (an existing experiment) the stored ledger and equity
    # evidence must be served, which only works once revision 20261021_0068 is applied.
    nil = "00000000-0000-4000-8000-000000000000"
    for name, path in (("explorer", f"/backtests/{nil}/trades"), ("trade_detail", f"/backtests/{nil}/trades/0")):
        status, headers, body = call(path, opener=opener)
        # A streamed response is already 200 when notFound() fires, so accept 200/404 plus the rendered state.
        check(f"{name}_unknown_experiment_not_found",
              status in (200, 404) and "could not be found" in body.lower() and TOKEN not in body)
    for leaf in ("trade-ledger", "equity-drawdown"):
        status, _, _ = call(f"/api/authorities?target=/operator-dashboard/experiments/{nil}/{leaf}", opener=opener)
        check(f"{leaf}_unknown_experiment_404", status == 404)
    experiment = os.environ.get("SMOKE_EXPERIMENT_ID", "").strip()
    if experiment:
        check("experiment_id_is_uuid", re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", experiment) is not None)
        for leaf in ("trade-ledger", "equity-drawdown"):
            status, _, payload = call(f"/api/authorities?target=/operator-dashboard/experiments/{experiment}/{leaf}", opener=opener)
            try:
                served = status == 200 and json.loads(payload).get("state") in ("AVAILABLE", "NOT_RECORDED", "UNAVAILABLE")
            except ValueError:
                served = False
            check(f"{leaf}_served_for_experiment", served)
        status, headers, body = call(f"/backtests/{experiment}/trades", opener=opener)
        check("explorer_page_for_experiment", status == 200 and "Trade Explorer" in body and TOKEN not in body
              and bool(headers.get("Content-Security-Policy")))
    status, _, payload = call(TARGET, opener=opener)
    try:
        authorities_ok = status == 200 and "total" in json.loads(payload)
    except ValueError:
        authorities_ok = False
    check("authorities_authenticated", authorities_ok)
    if not authorities_ok:
        print(f"DIAG authorities status={status} body_bytes={len(payload)}")
    check("mutation_refused_403", call("/api/terminal/commands", opener=opener, data={})[0] == 403)
    check("logout", call("/api/auth/logout", opener=opener, data={})[0] in (200, 303))
    check("logout_clears_cookie", not list(jar))
    failed = [name for name, ok in results if not ok]
    for name, ok in results:
        print(("PASS " if ok else "FAIL ") + name)
    print("SMOKE_PASS" if not failed else "SMOKE_FAIL " + ",".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
