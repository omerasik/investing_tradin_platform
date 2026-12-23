import { authorityUrl, type WorkspaceContext } from "./data-access";
import { readEvidence, type EvidenceResult } from "../operator-contracts";
import { parseWatchlist, savedWatchlist, screenerBackendQuery, validateScreenerView, type ScreenerQuery, type ScreenerView } from "./research-screener";
import { readSavedScreens, type SavedScreens } from "./saved-screens";

/** One read of the protected screener target; the response is contract-checked before any value is shown. */
export async function getScreener(ctx: WorkspaceContext, q: ScreenerQuery, ids: string[] = []): Promise<EvidenceResult<ScreenerView>> {
  const result = await readEvidence<unknown>(
    authorityUrl(ctx.origin, `/operator-dashboard/screener?${screenerBackendQuery(q, ids)}`),
    ctx.protectedApi,
    "The stock screener is unavailable.",
  );
  if (result.state !== "AVAILABLE") return result as EvidenceResult<ScreenerView>;
  const checked = validateScreenerView(result.value);
  return checked.ok ? { state: "AVAILABLE", value: checked.view } : { state: "ERROR", detail: `Screener evidence refused: ${checked.reason}` };
}

/** The saved watch list, or null when it cannot be read; null is never shown as an empty list. */
async function getSavedWatchlist(ctx: WorkspaceContext): Promise<string[] | null> {
  const result = await readEvidence<unknown>(authorityUrl(ctx.origin, "/personal-watchlist"), ctx.protectedApi, "The saved watch list is unavailable.");
  return result.state === "AVAILABLE" ? savedWatchlist(result.value) : null;
}

export type Watchlist = {
  ids: string[];
  /** False when the saved list cannot be read; the stars shown are then those kept in this browser. */
  saved: boolean;
  browserIds: string[];
};

/** The saved list, or this browser's stars while the saved one cannot be read. */
export async function getWatchlist(ctx: WorkspaceContext, cookie: string | undefined): Promise<Watchlist> {
  const browserIds = parseWatchlist(cookie);
  const ids = await getSavedWatchlist(ctx);
  return { ids: ids ?? browserIds, saved: ids !== null, browserIds };
}

/** The saved screens, or null when they cannot be read. */
export async function getSavedScreens(ctx: WorkspaceContext): Promise<SavedScreens | null> {
  const result = await readEvidence<unknown>(authorityUrl(ctx.origin, "/personal-saved-screens"), ctx.protectedApi, "Your saved screens are unavailable.");
  return result.state === "AVAILABLE" ? readSavedScreens(result.value) : null;
}
