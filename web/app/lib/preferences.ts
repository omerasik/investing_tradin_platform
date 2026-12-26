/**
 * Browser display preferences kept in plain, non-sensitive cookies so the server renders the
 * chosen appearance on the first byte (no flash, no inline script, no CSP nonce).
 * They carry no identity, grant nothing and are never read for any authority decision.
 *
 * ``system`` needs no server knowledge either: the stylesheet declares both schemes and the
 * browser picks one from the operating system before the first paint.
 */
export const THEME_COOKIE = "tip-theme";
export const SIDEBAR_COOKIE = "tip-sidebar";
export const DENSITY_COOKIE = "tip-density";
export const MARKET_COLORS_COOKIE = "tip-market-colors";
export const INTRO_COOKIE = "tip-intro";
export const LOCALE_COOKIE = "tip-language";

export type Theme = "system" | "dark" | "light";
export type Density = "comfortable" | "compact";
export type MarketColors = "green-red" | "blue-orange";

/** Follow the operating system unless the reader chose; anything unexpected falls back to that. */
export function parseTheme(value: string | undefined | null): Theme {
  return value === "light" || value === "dark" ? value : "system";
}

export function parseRail(value: string | undefined | null): boolean {
  return value === "rail";
}

export function parseDensity(value: string | undefined | null): Density {
  return value === "compact" ? "compact" : "comfortable";
}

export function parseMarketColors(value: string | undefined | null): MarketColors {
  return value === "blue-orange" ? "blue-orange" : "green-red";
}

/** The Home introduction is shown until the reader hides it. */
export function parseIntroHidden(value: string | undefined | null): boolean {
  return value === "hidden";
}

/** One-year, path-wide, Lax preference cookie; Secure whenever the page itself is served over HTTPS. */
export function preferenceCookie(name: string, value: string, secure: boolean): string {
  return `${name}=${value}; Path=/; Max-Age=31536000; SameSite=Lax${secure ? "; Secure" : ""}`;
}
