import React from "react";
import type { Definition } from "../../lib/performance-analytics";

/** Every exposed metric's formula, taken from the response so it can never drift from the calculation version. */
export function MetricDefinitions({ definitions }: { definitions: Definition[] }) {
  return (
    <dl className="xv-details-list" data-testid="metric-definitions">
      {definitions.map((d) => (
        <div key={d.name} id={`def-${d.name}`}>
          <dt>{d.name.replaceAll("_", " ")} <span className="text-fg-subtle">({d.unit})</span></dt>
          <dd className="num block [overflow-wrap:anywhere]">{d.formula}</dd>
        </div>
      ))}
    </dl>
  );
}
