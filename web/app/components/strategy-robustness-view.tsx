import React from "react";
import { DataTable } from "./data-table";
import {
  ROBUSTNESS_BANNER,
  robustnessCounts,
  robustnessMarkersIntact,
  sameSignText,
  statText,
  type StrategyLabParameterRobustness,
} from "../lib/strategy-lab-robustness";

/** Table of each recorded point against its axis-adjacent neighbours (stored text, no ranking, no verdict). */
export function StrategyRobustnessView({ view, metricLabel }: { view: StrategyLabParameterRobustness; metricLabel: string }) {
  if (!robustnessMarkersIntact(view)) {
    return <p className="empty-notice" data-robustness-state="MARKERS_MISSING">UNAVAILABLE: the response lacks the gross / no-verdict / holdout-not-read markers; not shown.</p>;
  }
  if (view.state !== "AVAILABLE") {
    return <p className="empty-notice" data-robustness-state="UNAVAILABLE">UNAVAILABLE: {view.reasons.join(", ") || "no reason recorded"}.</p>;
  }
  if (view.points.length === 0) {
    return <p className="empty-notice" data-robustness-state="EMPTY">No recorded point with a usable stored metric; nothing is imputed.</p>;
  }
  const totals = robustnessCounts(view.points);
  const names = Object.keys(view.points[0].parameters);
  return (
    <>
      <p data-robustness-counts>
        {totals.points} recorded points of {view.planned_point_count} planned; {view.unrecorded_point_count} without a usable single
        recorded metric; {totals.incomplete} with missing neighbours ({totals.missingNeighbours} missing neighbour slots, never imputed);{" "}
        {view.excluded_trial_count} trials excluded. Assessed axes: {view.assessed_axes.join(", ") || "none"};
        unassessed: {view.unassessed_axes.join(", ") || "none"}.
      </p>
      <DataTable caption={`${metricLabel}: each point against its axis-adjacent neighbours (stored text, search tier, gross)`} ariaLabel="Parameter stability">
        <thead>
          <tr>
            {names.map((name) => <th key={name} scope="col">{name}</th>)}
            <th scope="col">Point {metricLabel}</th>
            <th scope="col">Neighbour min</th>
            <th scope="col">Neighbour median</th>
            <th scope="col">Neighbour max</th>
            <th scope="col">Same sign</th>
            <th scope="col">Missing neighbours</th>
            <th scope="col">Worst neighbour − point</th>
          </tr>
        </thead>
        <tbody>
          {view.points.map((point) => (
            <tr key={point.space_index} data-complete={point.complete ? "yes" : "no"}>
              {names.map((name) => <td key={name} className="tabular-num">{point.parameters[name] ?? "UNAVAILABLE"}</td>)}
              <td className="tabular-num">{point.metric}</td>
              <td className="tabular-num">{statText(point.neighbour_min)}</td>
              <td className="tabular-num">{statText(point.neighbour_median)}</td>
              <td className="tabular-num">{statText(point.neighbour_max)}</td>
              <td className="tabular-num">{sameSignText(point)}</td>
              <td className="tabular-num" data-missing={point.missing_neighbour_count}>
                {point.missing_neighbour_count ? `${point.missing_neighbour_count} MISSING` : "none"}{point.complete ? "" : " · INCOMPLETE"}
              </td>
              <td className="tabular-num">{statText(point.worst_neighbour_minus_point)}</td>
            </tr>
          ))}
        </tbody>
      </DataTable>
      <p className="evidence-identity">
        Robustness hash <code title={view.robustness_hash ?? ""}>{view.robustness_hash ? view.robustness_hash.slice(0, 12) : "UNAVAILABLE"}</code>.
      </p>
      <ul className="selection-criteria" aria-label="Parameter stability criteria">
        {view.selection.map((line) => <li key={line}>{line}</li>)}
      </ul>
    </>
  );
}

export function RobustnessBanner() {
  return <>{ROBUSTNESS_BANNER.map((label) => <span key={label} className="badge" data-claim={label}>{label}</span>)}</>;
}
