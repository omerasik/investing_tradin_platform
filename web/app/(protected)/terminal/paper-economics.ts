import type {
  AccountPolicyResolution,
  EconomicsComponent,
  PaperEconomicsSection,
  PaperRiskView,
} from "../../lib/data-access";

/**
 * Pure presentation rules for paper economics and paper risk. The server decides every status; these
 * helpers only restate it. A figure is a return per unit of notional and is never formatted as money,
 * a percentage or a profit: it is shown as the server's exact decimal text with its unit label.
 */

/** Short unit label shown beside every economics figure. */
export const RETURN_UNIT_LABEL = "return per 1 of position value";

/** The exact decimal text plus its unit; never a currency symbol, a percentage or a rounded number. */
export function returnFigure(value: string | null | undefined): string {
  return value === null || value === undefined ? "—" : `${value} (${RETURN_UNIT_LABEL})`;
}

export type EconomicsRow = { component: string; status: string; figure: string; reasons: string[] };

function componentRow(component: string, item: EconomicsComponent): EconomicsRow {
  const figure = item.status !== "VERIFIED"
    ? "—"
    : item.by_scenario
      ? Object.entries(item.by_scenario).map(([name, row]) => `${name}: ${returnFigure(row.value)}`).join("; ")
      : returnFigure(item.value);
  return { component, status: item.status, figure, reasons: item.reasons };
}

/**
 * One row per economics component, each with its own status: realized gross, unrealized evidence, fees,
 * slippage, funding and net. A section that is not PROJECTED yields one row carrying its own state and reasons.
 */
export function economicsRows(economics: PaperEconomicsSection): EconomicsRow[] {
  if (economics.status !== "PROJECTED" || !economics.gross_realized || !economics.gross_unrealized
      || !economics.fees || !economics.slippage || !economics.funding || !economics.net) {
    return [{ component: "Paper result", status: economics.status, figure: "—", reasons: economics.reasons }];
  }
  const unrealized = economics.gross_unrealized;
  const net = economics.net;
  return [
    { component: "Closed trades, before costs", status: "REALIZED", figure: returnFigure(economics.gross_realized.value), reasons: [] },
    {
      component: "Open position, not in the net result", status: unrealized.status,
      figure: unrealized.status === "AVAILABLE" ? returnFigure(unrealized.value) : "—",
      reasons: unrealized.reasons,
    },
    componentRow("Fees", economics.fees),
    componentRow("Slippage", economics.slippage),
    componentRow("Funding", economics.funding),
    {
      component: "Net result, after costs", status: net.status,
      figure: net.status === "CONFIRMED" && net.by_scenario
        ? Object.entries(net.by_scenario).map(([name, value]) => `${name}: ${returnFigure(value)}`).join("; ")
        : "—",
      reasons: net.reasons,
    },
  ];
}

/** The net status a summary cell shows: the module's own word, or the section's state when nothing was projected. */
export function netCostability(economics: PaperEconomicsSection): string {
  return economics.status === "PROJECTED" && economics.net ? economics.net.status : economics.status;
}

/** Proposed sensitivity rows only ever come from the server; they are labelled and never part of net. */
export function sensitivityLabel(row: { name: string; cost_bps_per_side: string; value: string; in_net: false }): string {
  return `${row.name.replaceAll("_", " ")}: ${row.cost_bps_per_side} bps per buy or sell gives ${returnFigure(row.value)}. Proposed only, not in the net result.`;
}

/** The account policy as resolved: ACTIVE only when the resolver said so, otherwise its reasons. */
export function policySummary(policy: AccountPolicyResolution | null | undefined): { status: string; reasons: string[] } {
  if (!policy) return { status: "NOT_LOADED", reasons: ["NO_ACCOUNT_RESOLVED_FOR_THIS_VIEW"] };
  return { status: policy.status, reasons: [...policy.blocking, ...policy.unresolved] };
}

/** Sizing is shown only for an ALLOWED verdict; anything else reads "No size" and ``sizingReasons`` says why. */
export function sizingText(risk: PaperRiskView): string {
  return risk.status === "ALLOWED" && risk.sizing
    ? Object.entries(risk.sizing).map(([key, value]) => `${key.replaceAll("_", " ")}: ${value ?? "—"}`).join(", ") : "No size";
}

export function sizingReasons(risk: PaperRiskView): string[] {
  // "VERDICT_*" repeats the check's own result, which is shown beside it.
  return risk.status === "ALLOWED" && risk.sizing ? [] : risk.sizing_absent_reasons.filter((code) => !code.startsWith("VERDICT_"));
}

type StoredEvidence = {
  status: string; loaded: boolean; reasons: string[]; evidence_as_of?: string | null; recorded_at?: string | null;
  window_start?: string | null; window_end?: string | null;
};

/**
 * Why stored evidence is not shown, never conflated: nothing stored (NOT_LOADED), or a stored row that does not
 * re-derive (REFUSED). A loaded row returns nothing here: its own status and instants are shown instead.
 */
export function absentEvidenceText(evidence: StoredEvidence): string | undefined {
  if (evidence.status === "REFUSED") return "A record is stored but failed its check. It is not shown and not treated as missing.";
  return evidence.loaded ? undefined : "Nothing is stored for this candidate in this round.";
}

/** A recorded target: 1 is long, -1 is short, 0 is no position. */
export function sideText(value: number): string {
  return value === 1 ? "long" : value === -1 ? "short" : value === 0 ? "no position" : String(value);
}

/** The recorded target a risk view assessed, or that none was. Its decision time is shown beside it. */
export function targetText(risk: PaperRiskView): string {
  const target = risk.requested_target;
  return target ? `${target.symbol}, from ${sideText(target.target_from)} to ${sideText(target.target_to)}` : "No signal recorded";
}
