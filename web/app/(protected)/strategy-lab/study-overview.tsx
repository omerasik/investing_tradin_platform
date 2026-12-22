import React from "react";
import Link from "next/link";
import { Facts, Missing, PointList, RecordSection, When } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { Badge, StatusPill } from "../../components/ui/badge";
import { StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { Term } from "../../components/ui/tip";
import type { StrategyLabDatasetRef, StrategyLabEconomics, StrategyLabStudyDetail } from "../../lib/data-access";
import { reasonText } from "../../lib/research-reasons";
import { codeWords } from "../../lib/status-language";
import { MetricValue, metricLabel } from "./metric-value";
import { labHref, type Params } from "./study-address";

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

/** A recorded UTC day ("2026-06-01") as words. */
export function dayText(day: string | null | undefined): string {
  const time = day ? Date.parse(`${day.slice(0, 10)}T00:00:00Z`) : NaN;
  return Number.isNaN(time) ? "date not recorded" : DAY.format(time);
}

export function periodText(ref: StrategyLabDatasetRef): string {
  return `${dayText(ref.first_utc_day)} to ${dayText(ref.last_utc_day)}`;
}

export function lagText(micros: number | string): string {
  const value = typeof micros === "number" ? micros : /^\d+$/.test(micros) ? Number(micros) : NaN;
  return Number.isInteger(value) ? `${value / 1_000_000} s` : String(micros);
}

const OUTCOME_WORDS: Record<string, string> = {
  EVALUATED: "tested", INADMISSIBLE_PARAMETERS: "with settings that cannot be combined", PENDING: "waiting", FAILED: "failed", CANCELLED: "cancelled",
};

export function outcomeText(record: Record<string, number> | undefined): string | null {
  const entries = Object.entries(record ?? {}).filter(([, count]) => count > 0);
  return entries.length ? entries.map(([key, count]) => `${count} ${OUTCOME_WORDS[key] ?? codeWords(key).toLowerCase()}`).join(", ") : null;
}

/** What was tested, on which data, and what was kept back. */
export function TestedSection({ detail, dataLinks }: { detail: StrategyLabStudyDetail; dataLinks: React.ReactNode }) {
  const { summary, holdout, search } = detail;
  return (
    <RecordSection title="What was tested">
      <Facts items={[
        { label: "Instrument", value: summary.instrument },
        { label: "Strategy", value: `${codeWords(summary.strategy_family)}, version ${summary.strategy_version}` },
        { label: "Variants", value: `${summary.planned_trial_count} planned${outcomeText(detail.manifests.at(-1)?.outcomes) ? `: ${outcomeText(detail.manifests.at(-1)?.outcomes)}` : ""}` },
        { label: "How they were chosen", value: search.mode === "EXHAUSTIVE" ? "Every combination" : search.mode ? codeWords(String(search.mode)) : null },
        { label: "Registered", value: <When value={summary.registered_at} /> },
        { label: "May only use data before", value: <When value={summary.evaluation_upper_bound_exclusive} /> },
      ]} />
      <dl className="ui m-0 mt-4 grid gap-1.5">
        {detail.parameter_space.map((dimension) => (
          <div key={dimension.name} className="flex flex-wrap gap-x-2">
            <dt className="ui text-fg-muted">{codeWords(dimension.name)}:</dt>
            <dd className="ui num m-0">{(dimension.values ?? []).map((value) => codeWords(value)).join(", ") || <Missing />}</dd>
          </div>
        ))}
      </dl>
      <div className="mt-4">{dataLinks}</div>
      <p className="ui m-0 mt-3 text-fg-muted">
        {holdout ? <>
          Data from {dayText(holdout.boundary)} is the <Term id="holdout">holdout</Term> and is {holdout.state === "UNOPENED" ? "still unopened" : "opened"}.{" "}
          {holdout.evaluation_before_boundary ? "This study ends before it." : <strong className="text-negative-fg">This study reaches into it.</strong>}
        </> : "No holdout date is recorded, so it cannot be shown whether this study respects one."}
      </p>
    </RecordSection>
  );
}

/** The four layers from raw result to profit, and which of them exist. */
export function EconomicsSection({ economics }: { economics: StrategyLabEconomics | null }) {
  if (!economics) {
    return <RecordSection title="How far the results can be trusted"><StateNotice title="No cost information is available for this study" /></RecordSection>;
  }
  const scenarios = economics.hypothetical_slippage_scenarios;
  return (
    <RecordSection title="How far the results can be trusted" description="From the raw result to a real profit there are four steps. Only the steps marked available exist.">
      <section aria-label="Economics">
        <dl className="ui m-0 divide-y divide-line-subtle rounded-md border border-line-subtle">
          {([
            ["gross", "Before costs", <StatusPill key="s" status="AVAILABLE" />, "Every return on this page leaves out fees, spread, slippage and funding. A positive number is not a profit."],
            ["hypothetical", "Assumed costs", <StatusPill key="s" status={scenarios.length ? "AVAILABLE" : "NOT_CONFIGURED"} label={scenarios.length ? "Part of the study" : "None set"} />,
              scenarios.length
                ? scenarios.map((scenario) => Object.entries(scenario).map(([key, value]) => `${codeWords(key)}: ${String(value)}`).join(", ")).join("; ")
                : "No slippage assumption is approved for this study."],
            ["verified", "Verified costs", <StatusPill key="s" status={economics.verified_costs} />, <Reasons key="r" codes={economics.verified_cost_reasons} />],
            ["net", "Net profitability", <StatusPill key="s" status={economics.net_profitability} />, <Reasons key="r" codes={economics.net_profitability_reasons} />],
          ] as [string, string, React.ReactNode, React.ReactNode][]).map(([layer, name, state, meaning]) => (
            <div key={layer} data-economics={layer} className="grid gap-x-4 gap-y-1 px-3 py-2.5 sm:grid-cols-[9rem_8rem_minmax(0,1fr)]">
              <dt className="ui font-medium text-fg">{name}</dt>
              <dd className="ui m-0">{state}</dd>
              <dd className="ui m-0 text-fg-muted">{meaning}</dd>
            </div>
          ))}
        </dl>
      </section>
    </RecordSection>
  );
}

/** Recorded reasons as sentences; each keeps its exact code in the tooltip. */
export function Reasons({ codes }: { codes: readonly string[] }) {
  if (!codes.length) return <Missing>No reason is recorded.</Missing>;
  return <>{codes.map((code, index) => <React.Fragment key={code}>{index ? " " : null}<span title={code}>{reasonText(code)}</span></React.Fragment>)}</>;
}

/** The variants fixed by a rule before any further test, and their exact recalculation. */
export function CandidatesSection({ detail, params }: { detail: StrategyLabStudyDetail; params: Params }) {
  const set = detail.candidate_sets.at(-1);
  const rerun = detail.reruns.filter((item) => !set || item.candidate_set_hash === set.candidate_set_hash).at(-1);
  const description = "The best variants by a rule are written down before any further test, so they cannot be swapped later. Being chosen is not proof that a variant works.";
  if (!set) return <RecordSection title="Chosen candidates" description={description}><p className="ui m-0 text-fg-muted">No candidate is chosen for this study yet.</p></RecordSection>;
  const exact = new Map((rerun?.selected ?? []).map((item) => [item.trial_id, item]));
  const states = new Map(detail.candidate_states.map((item) => [item.trial_id, item]));
  const metric = String(set.rule.metric ?? "metric");
  const established = rerun?.claim === "DECIMAL_SELECTION_ESTABLISHED";
  return (
    <RecordSection title="Chosen candidates" description={description}>
      <p className="ui m-0 mb-3">
        Top {String(set.rule.top_k ?? set.candidates.length)} by {metricLabel(metric).toLowerCase()} out of {set.multiple_testing_trial_count} variants tested, fixed on <When value={set.recorded_at} />.{" "}
        {set.cutoff_tie ? "The last place was a tie. " : ""}
        {!rerun ? "No exact recalculation is recorded, so the ranks come from the fast search only."
          : established ? `An exact recalculation confirms the choice${rerun.changed_versus_search_selection ? ", with changes against the fast search" : ""}.`
            : "The exact recalculation did not confirm the choice."}
      </p>
      <DataTable caption="Chosen candidates" captionHidden ariaLabel="Chosen candidates">
        <thead>
          <tr>
            <th scope="col">Rank</th><th scope="col">Variant</th><th scope="col" className="r">{metricLabel(metric)}, fast search</th>
            <th scope="col" className="r">Exact rank</th><th scope="col" className="r">{metricLabel(metric)}, exact</th><th scope="col">Holdout test</th>
          </tr>
        </thead>
        <tbody>
          {set.candidates.map((candidate) => {
            const item = exact.get(candidate.trial_id);
            const state = states.get(candidate.trial_id);
            return (
              <tr key={candidate.trial_id}>
                <td className="num">{candidate.rank}</td>
                <td><Link href={labHref(params, { view: "variants", trial: candidate.trial_id })} title={candidate.trial_id}>{candidate.trial_id.slice(0, 8)}</Link></td>
                <td className="r"><MetricValue name={metric} value={candidate.metric_value} /></td>
                <td className="r num">{item ? item.rank : established ? "Not chosen" : <Missing>Not available</Missing>}</td>
                <td className="r"><MetricValue name={metric} value={item?.metric_value} /></td>
                <td>{state ? <StatusPill status={state.state} label={codeWords(state.state)} /> : <Missing>Not tested</Missing>}</td>
              </tr>
            );
          })}
        </tbody>
      </DataTable>
      {rerun ? (
        <TechnicalDetails summary="Exact recalculation details">
          <dl className="ui m-0 grid gap-1.5" data-rerun={rerun.claim}>
            {([
              ["Claim", <><code>{rerun.claim}</code>, <code>{rerun.economics}</code>{rerun.claim_ceiling ? <>, at most <code>{rerun.claim_ceiling}</code></> : null}</>],
              ["Recalculated", `${rerun.rerun_count} variants, order delay ${rerun.baseline_lag_micros === null ? "not recorded" : lagText(rerun.baseline_lag_micros)}, also tried ${rerun.sweep_lags_micros.map(lagText).join(", ") || "none"}`],
              ["Agreement with the search", Object.entries(rerun.reconciliation).map(([key, count]) => `${codeWords(key)} ${count}`).join(", ") || "not recorded"],
              ["Differences", `${rerun.held_divergence_bars} bars held differently, ${rerun.trade_count_divergence} trades different`],
              ["Reason", rerun.reason ? <code>{rerun.reason}</code> : "none"],
              ["Identity", <><code className="break-all">{rerun.rerun_hash}</code> for candidate set <code className="break-all">{set.candidate_set_hash}</code></>],
            ] as [string, React.ReactNode][]).map(([label, value]) => (
              <div key={label} className="flex flex-wrap gap-x-2"><dt className="ui text-fg-subtle">{label}:</dt><dd className="ui m-0 min-w-0">{value}</dd></div>
            ))}
          </dl>
        </TechnicalDetails>
      ) : null}
    </RecordSection>
  );
}

/** The badges every study carries: what kind of evidence it is. */
export function StudyBadges({ reasons }: { reasons?: readonly string[] }) {
  return (
    <>
      <Badge tone="warning" title="GROSS">Before costs</Badge>
      <Badge title={`SEARCH_NON_AUTHORITATIVE${reasons?.length ? `: ${reasons.join(", ")}` : ""}`}>Exploratory search</Badge>
    </>
  );
}

export function LimitsSection({ reasons }: { reasons: readonly string[] }) {
  return (
    <RecordSection title="Why these results decide nothing yet">
      <PointList items={reasons.map((code) => <span key={code} title={code}>{reasonText(code)}</span>)} empty="No reason is recorded." />
    </RecordSection>
  );
}
