import React from "react";
import { RobustnessBanner, StrategyRobustnessView } from "./strategy-robustness-view";
import type { StrategyLabParameterRobustness } from "../lib/strategy-lab-robustness";

/** Panel shell; the page supplies the already-fetched, evidence-checked state text or view. */
export function StrategyRobustnessPanel({ metricLabel, view, unavailableText, children }: {
  metricLabel: string | null; view: StrategyLabParameterRobustness | undefined; unavailableText: string | null; children?: React.ReactNode;
}) {
  return (
    <article className="panel margin-bottom-24" aria-label="Parameter stability" id="robustness">
      <h2><span>Parameter stability</span><RobustnessBanner /></h2>
      <p>
        Describes each recorded point against its axis-adjacent neighbours using stored development (search-tier, gross) results.
        It is a description, not validation: no threshold is approved, so there is no verdict and nothing is promotable. The holdout is
        not read. Verified costs and net profitability: UNAVAILABLE. A neighbour without a recorded metric is shown as missing, never imputed.
      </p>
      {children}
      {unavailableText ? <p className="empty-notice">{unavailableText}</p>
        : view && metricLabel ? <StrategyRobustnessView view={view} metricLabel={metricLabel} /> : null}
    </article>
  );
}
