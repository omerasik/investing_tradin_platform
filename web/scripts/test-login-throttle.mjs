import assert from "node:assert/strict";

import { clientKey, createLoginThrottle, MAX_CLIENTS, PER_CLIENT, WINDOW_MS } from "../app/lib/login-throttle.ts";

// The client is the entry the nearest proxy appended; a spoofed first entry does not choose it.
assert.equal(clientKey("6.6.6.6, 203.0.113.9"), "203.0.113.9");
assert.equal(clientKey(" 203.0.113.9 "), "203.0.113.9");
assert.equal(clientKey(null), "direct");
assert.equal(clientKey(""), "direct");

// Per client: PER_CLIENT failures, then refused until the oldest failure leaves the window.
{
  const t = createLoginThrottle();
  for (let i = 0; i < PER_CLIENT; i += 1) {
    assert.deepEqual(t.check("a", 1000 + i), { allowed: true });
    t.fail("a", 1000 + i);
  }
  const refused = t.check("a", 2000);
  assert.equal(refused.allowed, false);
  assert.equal(refused.retryAfterMs, 1000 + WINDOW_MS - 2000);
  assert.deepEqual(t.check("b", 2000), { allowed: true }, "another client is not affected");
  assert.deepEqual(t.check("a", 1000 + WINDOW_MS), { allowed: true }, "the oldest failure has left the window");
}

// A correct password clears that client's failures.
{
  const t = createLoginThrottle();
  for (let i = 0; i < PER_CLIENT - 1; i += 1) t.fail("a", i);
  t.succeed("a");
  for (let i = 0; i < PER_CLIENT - 1; i += 1) t.fail("a", 100 + i);
  assert.deepEqual(t.check("a", 200), { allowed: true });
}

// No shared limit: failures from many clients never keep the owner out.
{
  const t = createLoginThrottle();
  for (let i = 0; i < 1000; i += 1) t.fail(`client-${i}`, i);
  assert.deepEqual(t.check("owner", 1000), { allowed: true });
}

// Memory stays bounded: stale clients are dropped when the table is full.
{
  const t = createLoginThrottle();
  for (let i = 0; i < MAX_CLIENTS; i += 1) t.fail(`old-${i}`, 0);
  t.fail("new", WINDOW_MS + 1);
  for (let i = 0; i < PER_CLIENT - 1; i += 1) t.fail("new", WINDOW_MS + 2 + i);
  assert.equal(t.check("new", WINDOW_MS + 10).allowed, false, "the new client is counted after stale ones were dropped");
  assert.deepEqual(t.check("old-1", WINDOW_MS + 10), { allowed: true });
}

console.log("login throttle: ok");
