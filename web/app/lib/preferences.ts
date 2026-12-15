/**
 * Browser display preferences kept in plain, non-sensitive cookies so the server renders the
 * chosen theme and sidebar width on the first byte (no flash, no inline script, no CSP nonce).
 * They carry no identity, grant nothing and are never read for any authority decision.
 */
export const THEME_COOKIE = "tip-theme";
export const SIDEBAR_COOKIE = "tip-sidebar";

export type Theme = "dark" | "light";

/** Dark unless the reader chose light; anything unexpected falls back to the default. */
export function parseTheme(value: string | undefined | null): Theme {
  return value === "light" ? "light" : "dark";
}

export function parseRail(value: string | undefined | null): boolean {
  return value === "rail";
}

/** One-year, path-wide, Lax preference cookie; Secure whenever the page itself is served over HTTPS. */
export function preferenceCookie(name: string, value: string, secure: boolean): string {
  return `${name}=${value}; Path=/; Max-Age=31536000; SameSite=Lax${secure ? "; Secure" : ""}`;
}
