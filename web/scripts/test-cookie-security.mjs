import assert from "node:assert/strict";

import { resolveCookieSecurity } from "../app/lib/cookie-security.ts";

const r = (url, proto, fhost, host) => resolveCookieSecurity(url, proto, fhost, host);

// https is Secure, from the URL or from the (first) forwarded token.
assert.deepEqual(r("https://h.ts.net/x", null, null, "h.ts.net"), { ok: true, secure: true });
assert.deepEqual(r("http://127.0.0.1:3000/x", "https", "h.ts.net", "127.0.0.1:3000"), { ok: true, secure: true });
assert.deepEqual(r("http://127.0.0.1:3000/x", "https,http", null, "127.0.0.1:3000"), { ok: true, secure: true });
assert.deepEqual(r("http://127.0.0.1:3000/x", " HTTPS ", null, null), { ok: true, secure: true });

// Plain http is allowed (non-Secure) only on loopback.
for (const host of ["127.0.0.1:3000", "localhost:3000", "localhost", "[::1]:3000", "[::1]"]) {
  assert.deepEqual(r(`http://${host}/x`, null, null, host), { ok: true, secure: false }, host);
}
assert.deepEqual(r("http://127.0.0.1:3000/x", "http", null, "127.0.0.1:3000"), { ok: true, secure: false });

// Everything else is refused, never silently downgraded to a non-Secure cookie.
assert.deepEqual(r("http://127.0.0.1:3000/x", null, "h.ts.net", "127.0.0.1:3000"), { ok: false });
assert.deepEqual(r("http://h.ts.net/x", null, null, "h.ts.net"), { ok: false });
assert.deepEqual(r("http://h.ts.net/x", "http", null, "h.ts.net"), { ok: false });
assert.deepEqual(r("http://127.0.0.1:3000/x", "ftp", null, "127.0.0.1:3000"), { ok: false });
assert.deepEqual(r("http://evil-localhost.example/x", null, null, "evil-localhost.example"), { ok: false });
assert.deepEqual(r("http://localhost.evil.example/x", null, null, "localhost.evil.example"), { ok: false });
assert.deepEqual(r("http://x/x", null, null, null), { ok: false });
assert.deepEqual(r("not-a-url", null, null, null), { ok: false });

console.log("PASS: session cookie Secure decision is fail-closed (https secure, loopback http only, else refused).");
