import React from "react";
import { StatusPill } from "./ui/badge";
import { Term } from "./ui/tip";

/**
 * The paper-trading boundary in one line. The kill switch and the platform risk status are copied from the
 * operations read model, never inferred, and nothing here can change them.
 */
export function PaperRiskStrip({ killSwitchState, riskStatus }: { killSwitchState?: string; riskStatus?: string }) {
  return (
    <aside role="status" aria-label="Paper trading boundary"
      className="ui mb-5 flex flex-wrap items-center gap-x-6 gap-y-2 rounded-lg border border-line bg-surface px-4 py-3 text-sm">
      <span><strong>Paper only.</strong> No broker, no real order, no real money.</span>
      <span className="flex items-center gap-2"><span className="text-fg-muted"><Term id="kill-switch">Kill switch</Term></span>
        {killSwitchState ? <StatusPill status={killSwitchState} /> : "Not reported"}</span>
      <span className="flex items-center gap-2"><span className="text-fg-muted">Platform risk checks</span>
        {riskStatus ? <StatusPill status={riskStatus} /> : "Not reported"}</span>
    </aside>
  );
}
