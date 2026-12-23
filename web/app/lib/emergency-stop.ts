import type { CommandCenterEvidence, EvidenceResult } from "../operator-contracts";

export type ActiveStop = { scope: string; switchedOnAt: string; actor: string };
/** ``unknown`` covers a server without the log and a log that could not be read. It never reads as "not active". */
export type EmergencyStop = { state: "on"; stops: ActiveStop[] } | { state: "off" } | { state: "unknown"; why: string };

const text = (value: unknown) => (typeof value === "string" && value ? value : undefined);

/** The paper emergency stop from the platform overview. Anything unexpected in the answer is unknown. */
export function emergencyStop(command: EvidenceResult<CommandCenterEvidence>): EmergencyStop {
  if (command.state !== "AVAILABLE") return { state: "unknown", why: "Could not be read" };
  const entry = command.value.states.find((item) => item.id === "kill-switch");
  if (!entry || entry.freshness === "NO_CONFIGURED_SOURCE") return { state: "unknown", why: "Not connected" };
  const active = entry.details.active;
  if (!Array.isArray(active)) return { state: "unknown", why: "Could not be read" };
  const stops: ActiveStop[] = [];
  for (const item of active as Record<string, unknown>[]) {
    const scope = text(item?.scope), switchedOnAt = text(item?.switched_on_at), actor = text(item?.actor);
    if (!scope || !switchedOnAt || !actor) return { state: "unknown", why: "Could not be read" };
    stops.push({ scope, switchedOnAt, actor });
  }
  if (entry.status === "BLOCKED" && stops.length) return { state: "on", stops };
  return entry.status === "AVAILABLE" && !stops.length ? { state: "off" } : { state: "unknown", why: "Could not be read" };
}

/** What a stop covers. An order names no exchange and no asset class, so a stop on one of them stops every order. */
export function stopWords(scope: string): string {
  if (scope === "GLOBAL") return "Every paper order";
  const at = scope.indexOf(":"), kind = scope.slice(0, at), value = scope.slice(at + 1);
  switch (kind) {
    case "INSTRUMENT": return `Paper orders in ${value}`;
    case "STRATEGY": return `Paper orders of strategy ${value}`;
    case "ACCOUNT": return `Paper orders of account ${value}`;
    case "BROKER": return `Paper orders through ${value}`;
    case "EXCHANGE": return `Every paper order (set for exchange ${value})`;
    case "ASSET_CLASS": return `Every paper order (set for asset class ${value})`;
    default: return scope;
  }
}
