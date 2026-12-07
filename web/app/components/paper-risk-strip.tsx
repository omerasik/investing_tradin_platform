import React from "react";
import { StatusBadge } from "./status-badge";

/** Read-only paper-trading boundary strip. Kill-switch state is copied from the SRE read model, never inferred. */
export function PaperRiskStrip({ killSwitchState, riskStatus }: { killSwitchState?: string; riskStatus?: string }) {
  return (
    <aside className="metrics-strip" role="status" aria-label="Paper trading boundary">
      <div className="metric-card">
        <span className="metric-label">Mode</span>
        <span className="metric-value">PAPER / RESEARCH ONLY</span>
        <span className="metric-sub">Live trading: DISABLED. No orders, broker or real funds.</span>
      </div>
      <div className="metric-card">
        <span className="metric-label">Kill Switch</span>
        <span className="metric-value">{killSwitchState ? <StatusBadge status={killSwitchState} /> : "UNAVAILABLE"}</span>
        <span className="metric-sub">Reported by the operations read model; this console cannot change it.</span>
      </div>
      <div className="metric-card">
        <span className="metric-label">Platform Risk Status</span>
        <span className="metric-value">{riskStatus ? <StatusBadge status={riskStatus} /> : "UNAVAILABLE"}</span>
        <span className="metric-sub">Per-decision limit evidence is shown in the inspector.</span>
      </div>
    </aside>
  );
}
