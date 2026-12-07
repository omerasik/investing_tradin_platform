import type { StrategyLabEvidenceIdentity } from "./data-access";

/**
 * Parameter-neighbourhood ("stability") view of recorded Strategy Lab results. Mirrors the
 * server's ``StrategyLabParameterRobustnessView``. Every decimal is the server's stored text; the
 * browser only counts integers and never parses, compares or aggregates a financial value.
 * The view is a description: no verdict, no threshold, no net profitability, holdout not read.
 */

export type StrategyLabRobustnessPoint = {
  space_index: number;
  parameters: Record<string, string>;
  metric: string;
  neighbour_count: number;
  missing_neighbour_count: number;
  complete: boolean;
  same_sign_neighbour_count: number;
  neighbour_min: string | null;
  neighbour_median: string | null;
  neighbour_max: string | null;
  worst_neighbour_minus_point: string | null;
};

export type StrategyLabParameterRobustness = {
  state: "AVAILABLE" | "UNAVAILABLE";
  numeric_tier: "SEARCH_NON_AUTHORITATIVE";
  economics: "GROSS_NON_PROMOTABLE";
  claim: string;
  verdict: "NONE_NO_THRESHOLD_APPROVED";
  net_profitability: "UNAVAILABLE";
  holdout_data: "NOT_READ";
  evidence: StrategyLabEvidenceIdentity;
  metric: string | null;
  reasons: string[];
  assessed_axes: string[];
  unassessed_axes: string[];
  planned_point_count: number;
  unrecorded_point_count: number;
  excluded_trial_count: number;
  points: StrategyLabRobustnessPoint[];
  robustness_hash: string | null;
  selection: string[];
};

/** Labels shown with the view; fixed text, never derived from the response. */
export const ROBUSTNESS_BANNER = [
  "GROSS",
  "NON-PROMOTABLE",
  "NO VERDICT",
  "HOLDOUT NOT READ",
] as const;

export function robustnessPath(studyId: string, metric: string): string {
  return `/operator-dashboard/strategy-lab/studies/${encodeURIComponent(studyId)}/robustness?metric=${encodeURIComponent(metric)}`;
}

/** The view is rendered as AVAILABLE only when the response still carries every fail-closed marker. */
export function robustnessMarkersIntact(view: StrategyLabParameterRobustness): boolean {
  return view.numeric_tier === "SEARCH_NON_AUTHORITATIVE"
    && view.economics === "GROSS_NON_PROMOTABLE"
    && view.verdict === "NONE_NO_THRESHOLD_APPROVED"
    && view.net_profitability === "UNAVAILABLE"
    && view.holdout_data === "NOT_READ";
}

/** Integer counts only; an empty list yields zeros, never an invented ratio. */
export function robustnessCounts(points: StrategyLabRobustnessPoint[]): {
  points: number; incomplete: number; missingNeighbours: number;
} {
  return {
    points: points.length,
    incomplete: points.filter((point) => !point.complete).length,
    missingNeighbours: points.reduce((sum, point) => sum + point.missing_neighbour_count, 0),
  };
}

/** ``null`` statistics are shown as UNAVAILABLE, not as 0 or blank. */
export function statText(value: string | null): string {
  return value === null ? "UNAVAILABLE" : value;
}

export function sameSignText(point: StrategyLabRobustnessPoint): string {
  return `${point.same_sign_neighbour_count} of ${point.neighbour_count}`;
}
