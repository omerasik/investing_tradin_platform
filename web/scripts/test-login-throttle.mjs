import assert from "node:assert/strict";

import { clientKey, createLoginThrottle, OVERALL, PER_CLIENT, WINDOW_MS } from "../app/lib/login-throttle.ts";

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

// Overall: failures from many clients together close sign-in for everyone.
{
  const t = createLoginThrottle();
  for (let i = 0; i < OVERALL; i += 1) t.fail(`client-${i}`, i);
  const refused = t.check("owner", OVERALL);
  assert.equal(refused.allowed, false);
  assert.ok(refused.retryAfterMs > 0 && refused.retryAfterMs <= WINDOW_MS);
  assert.deepEqual(t.check("owner", WINDOW_MS + OVERALL), { allowed: true });
}

console.log("login throttle: ok");
