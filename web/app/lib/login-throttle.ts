// Limits failed sign-ins, so a password cannot be guessed by trying many.
//
// Kept in the memory of the one site process (the terminal is a single process for a single
// owner). It counts only FAILED attempts inside a sliding window: after PER_CLIENT failures a
// client waits until its oldest failure leaves the window. There is deliberately no limit shared
// by all clients: a stranger could then keep the owner out for as long as they keep failing.
// Guessing from many addresses is answered instead by the password's length, which the sign-in
// route requires to be at least 16 characters over the internet.
// A refused attempt is not checked against the password at all. A correct password clears
// that client's failures. The client is the last X-Forwarded-For entry, which the reverse
// proxy in front of the site appends; without one, all requests share one client.

export const WINDOW_MS = 15 * 60 * 1000;
export const PER_CLIENT = 5;
export const MAX_CLIENTS = 10_000;

export type LoginThrottle = {
  check(client: string, now: number): { allowed: true } | { allowed: false; retryAfterMs: number };
  fail(client: string, now: number): void;
  succeed(client: string): void;
};

export function clientKey(forwardedFor: string | null): string {
  const parts = (forwardedFor ?? "").split(",").map((part) => part.trim()).filter(Boolean);
  return parts.length ? parts[parts.length - 1] : "direct";
}

export function createLoginThrottle(): LoginThrottle {
  const byClient = new Map<string, number[]>();

  const recent = (times: number[], now: number) => times.filter((time) => now - time < WINDOW_MS);
  const waitFor = (times: number[], now: number) => Math.max(1, times[0] + WINDOW_MS - now);

  return {
    check(client, now) {
      const mine = recent(byClient.get(client) ?? [], now);
      if (mine.length) byClient.set(client, mine);
      else byClient.delete(client);
      if (mine.length >= PER_CLIENT) return { allowed: false, retryAfterMs: waitFor(mine, now) };
      return { allowed: true };
    },
    fail(client, now) {
      if (!byClient.has(client) && byClient.size >= MAX_CLIENTS) {
        for (const [key, times] of byClient) {
          if (!recent(times, now).length) byClient.delete(key);
        }
        if (byClient.size >= MAX_CLIENTS) return; // more than MAX_CLIENTS clients failing at once: memory stays bounded
      }
      byClient.set(client, [...recent(byClient.get(client) ?? [], now), now]);
    },
    succeed(client) {
      byClient.delete(client);
    },
  };
}

// One throttle for the site process.
export const loginThrottle = createLoginThrottle();
