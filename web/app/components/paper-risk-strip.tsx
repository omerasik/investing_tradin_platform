import React from "react";
import Link from "next/link";
import { stopWords, type EmergencyStop } from "../lib/emergency-stop";
import { StatusPill } from "./ui/badge";
import { Term } from "./ui/tip";

/** On, off, or why it is not known. */
export function StopState({ stop }: { stop: EmergencyStop }) {
  if (stop.state === "unknown") return <span className="text-fg-muted">{stop.why}</span>;
  return stop.state === "on" ? <StatusPill status="BLOCKED" label="On" tone="negative" /> : <StatusPill status="AVAILABLE" label="Off" />;
}

/**
 * The paper-trading boundary in one line. The emergency stop comes from its own log and the platform risk status
 * from the operations read model. Neither is inferred, and nothing here can change them.
 */
export function PaperRiskStrip({ stop, riskStatus }: { stop: EmergencyStop; riskStatus?: string }) {
  return (
    <aside role="status" aria-label="Paper trading boundary"
      className="ui mb-5 flex flex-wrap items-center gap-x-6 gap-y-2 rounded-lg border border-line bg-surface px-4 py-3 text-sm">
      <span><strong>Paper only.</strong> No broker, no real order, no real money.</span>
      <span className="flex flex-wrap items-center gap-2"><span className="text-fg-muted"><Term id="kill-switch">Emergency stop</Term></span>
        <StopState stop={stop} />
        {stop.state === "on" ? <Link href="/operations#stop" className="text-accent-fg">{stop.stops.length === 1 ? stopWords(stop.stops[0].scope) : `${stop.stops.length} stops`}</Link> : null}</span>
      <span className="flex items-center gap-2"><span className="text-fg-muted">Platform risk checks</span>
        {riskStatus ? <StatusPill status={riskStatus} /> : "Not reported"}</span>
    </aside>
  );
}
