import { SCREENER_METRICS, parseScreenerQuery, screenerHref, type ScreenerQuery } from "./research-screener";

/** Saved screens: named screener conditions. They hold what was asked, never what was found. */
export type Screen = { query: string; asset_class: string; filters: string[]; sort: string; columns: string };
export type SavedScreen = { name: string; screen: Screen; saved_at: string };
export type SavedScreens = { screens: SavedScreen[]; maximum: number };

const rec = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** The saved screens, or null when the answer is not that; null is never shown as "none saved". */
export function readSavedScreens(value: unknown): SavedScreens | null {
  if (!rec(value) || !Array.isArray(value.screens) || typeof value.maximum !== "number") return null;
  const valid = value.screens.every((item) => rec(item) && typeof item.name === "string" && item.name !== "" && typeof item.saved_at === "string" && rec(item.screen)
    && [item.screen.query, item.screen.asset_class, item.screen.sort, item.screen.columns].every((text) => typeof text === "string")
    && Array.isArray(item.screen.filters) && item.screen.filters.every((text) => typeof text === "string"));
  return valid ? (value as unknown as SavedScreens) : null;
}

/** The part of the screener's state that is saved. The as-of day, the comparison and the page number are not. */
export function screenOf(q: ScreenerQuery): Screen {
  return { query: q.query, asset_class: q.assetClass, filters: q.filters, sort: q.sort, columns: q.columns };
}

/** The screener page with these conditions, written the same way for a saved screen and for the open page. */
export function screenHref(screen: Screen): string {
  const { query, assetClass, filters, sort, columns } = parseScreenerQuery({ query: screen.query, asset_class: screen.asset_class, filter: screen.filters, sort: screen.sort, columns: screen.columns }, SCREENER_METRICS);
  return screenerHref({ query, assetClass, filters: [...filters].sort(), sort, columns });
}

/** Whether there is anything to save: the untouched screener is not a screen. */
export const isChosen = (screen: Screen): boolean => screenHref(screen) !== screenerHref({});

/** What to tell the reader after a refused change. */
export function saveProblem(status: number, body: unknown, maximum: number): string {
  const detail = rec(body) ? body.detail : undefined;
  if (detail === "saved_screens_are_full") return `Not saved: you can keep at most ${maximum} screens. Remove one first.`;
  if (detail === "screen_name_invalid") return "Not saved: type a name of 1 to 60 characters.";
  return status === 403 ? "Not saved: you may not change saved screens." : "Not saved. Try again.";
}
