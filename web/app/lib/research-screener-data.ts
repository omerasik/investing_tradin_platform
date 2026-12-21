import { authorityUrl, type WorkspaceContext } from "./data-access";
import { readEvidence, type EvidenceResult } from "../operator-contracts";
import { screenerBackendQuery, validateScreenerView, type ScreenerQuery, type ScreenerView } from "./research-screener";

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
