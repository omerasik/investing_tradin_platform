import React from "react";
import Link from "next/link";
import { FREQUENCIES, type PerformanceQuery } from "../../lib/performance-analytics";

/**
 * The operator's explicit rolling-window assumptions. Every field starts empty (or on "choose"): the platform
 * has no default window, valuation frequency, annualisation or risk-free rate, and none is applied for you.
 */
export function AssumptionsForm({ experimentId, query }: { experimentId: string; query: PerformanceQuery }) {
  return (
    <form method="GET" action={`/backtests/${experimentId}/performance`} className="perf-form" aria-label="Rolling analytics assumptions" data-testid="assumptions-form">
      <label>Window length (periods)
        <input name="window_length" type="number" inputMode="numeric" min={2} max={100000} step={1} required defaultValue={query.window_length} placeholder="e.g. 20" />
      </label>
      <label>Valuation frequency
        <select name="valuation_frequency" required defaultValue={query.valuation_frequency}>
          <option value="" disabled>Choose…</option>
          {FREQUENCIES.map((f) => <option key={f} value={f}>{f}</option>)}
        </select>
      </label>
      <label>Periods per year
        <input name="periods_per_year" type="number" inputMode="numeric" min={1} max={366} step={1} required defaultValue={query.periods_per_year} placeholder="e.g. 252" />
      </label>
      <label>Risk-free rate per period (fraction)
        <input name="risk_free_per_period" type="text" inputMode="decimal" pattern="[0-9]+(\.[0-9]{1,18})?" required defaultValue={query.risk_free_per_period} placeholder="e.g. 0 or 0.0001" />
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <button type="submit" className="filter-apply-btn" data-testid="apply-assumptions">Apply assumptions</button>
        {query.window_length || query.valuation_frequency || query.periods_per_year || query.risk_free_per_period
          ? <Link href={`/backtests/${experimentId}/performance`} className="filter-reset-btn">Clear</Link> : null}
      </div>
    </form>
  );
}
