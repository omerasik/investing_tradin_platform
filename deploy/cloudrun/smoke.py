"""Black-box smoke test of a deployed terminal. Standard library only.

    SMOKE_BASE_URL=https://<service-url> SMOKE_VIEW_TOKEN=<login credential> \
        python3 deploy/cloudrun/smoke.py

The credential is read from the environment, never argv or logs. Only status facts are printed.
"""

from __future__ import annotations

import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ["SMOKE_BASE_URL"].rstrip("/")
TOKEN = os.environ["SMOKE_VIEW_TOKEN"]
TARGET = "/api/authorities?target=/operator-dashboard/strategy-lab/studies"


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
    status, _, payload = call(TARGET, opener=opener)
    check("authorities_authenticated", status == 200 and "total" in json.loads(payload))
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
