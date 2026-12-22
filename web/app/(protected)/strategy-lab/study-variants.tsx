import React from "react";
import Link from "next/link";
import { Facts, Missing, RecordSection, When } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { Badge, StatusPill } from "../../components/ui/badge";
import { buttonClass } from "../../components/ui/button";
import { StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { stateText, type StrategyLabTrial, type StrategyLabTrialDetail, type StrategyLabTrialPage, type StrategyLabTrialQuery } from "../../lib/data-access";
import { codeWords } from "../../lib/status-language";
import type { EvidenceResult } from "../../operator-contracts";
import { candidateHref, terminalContext, terminalQuery } from "../terminal/compare-section";
import { MetricValue, metricLabel } from "./metric-value";
import { lagText, Reasons } from "./study-overview";
import { labHref, type Params } from "./study-address";

/** Columns of the variants table, when the study records them. Every other result is in the variant's details. */
const COLUMNS = ["total_return", "sharpe_daily_annualized", "max_drawdown", "trades", "break_even_bps_per_side"] as const;
/** Stored beside the results but not results. */
export const DESCRIPTIVE_KEYS: ReadonlySet<string> = new Set(["cost_mode", "numeric_tier", "reason"]);

/** The table's results first, then the rest in stored order. */
function resultRows(metrics: Record<string, string | null>): [string, string | null][] {
  const place = (key: string) => { const index = (COLUMNS as readonly string[]).indexOf(key); return index < 0 ? COLUMNS.length : index; };
  return Object.entries(metrics).filter(([key]) => !DESCRIPTIVE_KEYS.has(key)).sort(([a], [b]) => place(a) - place(b));
}
const OUTCOMES = [["ALL", "All"], ["EVALUATED", "Tested"], ["INADMISSIBLE_PARAMETERS", "Settings cannot be combined"], ["PENDING", "Waiting"]] as const;
export const PAGE_SIZES = [10, 25, 50, 100] as const;

/** A setting's value; one recorded as a word is written as words. */
export function settingValue(value: string): string {
  return /^[a-z_]+$/.test(value) ? codeWords(value) : value;
}

function settingsText(parameters: Record<string, string>): string {
  return Object.entries(parameters).map(([key, value]) => `${codeWords(key)} ${settingValue(value)}`).join(", ");
}

function SortHeader({ label, sortKey, query, params, right }: { label: string; sortKey: string; query: StrategyLabTrialQuery; params: Params; right?: boolean }) {
  const active = query.sort === sortKey;
  const next = active && query.direction === "desc" ? "asc" : active || sortKey !== "ordinal" ? "desc" : "asc";
  return (
    <th scope="col" className={right ? "r" : undefined} aria-sort={active ? (query.direction === "asc" ? "ascending" : "descending") : "none"}>
      <Link href={labHref(params, { sort: sortKey, dir: next, offset: undefined, trial: undefined })} scroll={false}>
        {label}{active ? <span aria-hidden="true">{query.direction === "asc" ? " ▲" : " ▼"}</span> : null}
      </Link>
    </th>
  );
}

function VariantRow({ trial, columns, params, same }: { trial: StrategyLabTrial; columns: readonly string[]; params: Params; same: ReadonlySet<string> }) {
  const settings = Object.entries(trial.parameters).filter(([key]) => !same.has(key));
  return (
    <tr data-outcome={trial.outcome}>
      <th scope="row"><Link href={labHref(params, { trial: trial.trial_id })} scroll={false}>{trial.ordinal}</Link></th>
      <td className="min-w-44">{settingsText(settings.length ? Object.fromEntries(settings) : trial.parameters)}</td>
      {trial.outcome === "EVALUATED"
        ? columns.map((key) => <td key={key} className="r"><MetricValue name={key} value={trial.metrics[key]} /></td>)
        : <td colSpan={Math.max(1, columns.length)} className="text-fg-muted">{trial.outcome === "PENDING" ? "No result yet." : <>Not tested: {trial.metrics.reason ?? "no reason is recorded"}</>}</td>}
      <td>{trial.frozen_rank === null ? null : <Badge tone="accent">Candidate {trial.frozen_rank}</Badge>}</td>
    </tr>
  );
}

export function VariantsSection({ result, query, params, metricKeys, same }: {
  result: EvidenceResult<StrategyLabTrialPage> | undefined; query: StrategyLabTrialQuery; params: Params; metricKeys: string[];
  /** Settings with one value in the whole study: they tell no two variants apart, so the table leaves them out. */
  same: ReadonlySet<string>;
}) {
  const trials = result?.state === "AVAILABLE" ? result.value : undefined;
  const preferred = COLUMNS.filter((key) => metricKeys.includes(key));
  const columns = preferred.length ? preferred : metricKeys;
  return (
    <RecordSection title="All variants" description="Sorted by the exact stored values. The best row is the best of many tries, so part of it is luck. Open a row for every stored value.">
      <FilterBar ariaLabel="Variant filters"
        resetHref={labHref({ terminal_context: params.terminal_context, study: params.study, family: params.family, instrument: params.instrument, view: "variants" })}
        groups={[
          { id: "trial-outcome", name: "outcome", label: "Outcome", defaultValue: query.outcome, options: OUTCOMES.map(([value, label]) => ({ value, label })) },
          { id: "trial-limit", name: "limit", label: "Rows", defaultValue: String(query.limit), options: PAGE_SIZES.map((size) => ({ value: String(size), label: String(size) })) },
          { id: "trial-frozen", name: "frozen", label: "Show", defaultValue: query.frozenOnly ? "1" : "", options: [{ value: "", label: "Every variant" }, { value: "1", label: "Chosen candidates only" }] },
        ]}>
        <Carry params={params} keys={["study", "view", "family", "instrument", "study_offset", "sort", "dir", "hx", "hy", "hm", "hf"]} />
      </FilterBar>
      {trials && trials.items.length ? (
        <>
          <DataTable caption={`Variants ${trials.page.offset + 1} to ${trials.page.offset + trials.page.returned} of ${trials.total}, before costs`} ariaLabel="Variant results">
            <thead>
              <tr>
                <SortHeader label="No." sortKey="ordinal" query={query} params={params} />
                <th scope="col">Settings</th>
                {columns.map((key) => <SortHeader key={key} label={metricLabel(key)} sortKey={key} query={query} params={params} right />)}
                <th scope="col">Chosen</th>
              </tr>
            </thead>
            <tbody>{trials.items.map((trial) => <VariantRow key={trial.trial_id} trial={trial} columns={columns} params={params} same={same} />)}</tbody>
          </DataTable>
          {trials.page.has_more || trials.page.offset > 0 ? (
            <Pagination limit={trials.page.limit} offset={trials.page.offset} returned={trials.page.returned} hasMore={trials.page.has_more}
              basePath="/strategy-lab" searchParams={{ ...params, view: "variants", offset: undefined, limit: undefined, trial: undefined }} />
          ) : null}
        </>
      ) : (
        <StateNotice title={!trials ? "The variants could not be read" : trials.total ? "This page is past the last variant" : "No variant matches"}>
          {!trials ? (result ? stateText(result) : null) : trials.total ? "Go back to an earlier page." : "Change or reset the filters."}
        </StateNotice>
      )}
    </RecordSection>
  );
}

/** Hidden inputs carrying the page state a form does not itself edit. */
export function Carry({ params, keys }: { params: Params; keys: (keyof Params)[] }) {
  return <>{params.terminal_context ? <input type="hidden" name="terminal_context" value={params.terminal_context} /> : null}
    {keys.map((key) => (params[key] ? <input key={key} type="hidden" name={key} value={params[key]} /> : null))}</>;
}

/** One variant: its settings, every stored result, the exact recalculation and what is recorded about it since. */
export function VariantDetail({ studyId, trialId, result, params }: {
  studyId: string; trialId: string; result: EvidenceResult<StrategyLabTrialDetail>; params: Params;
}) {
  const detail = result.state === "AVAILABLE" ? result.value : undefined;
  const context = terminalContext(params.terminal_context);
  return (
    <article id="trial-detail" aria-label="Variant details" className="ui rounded-md border border-line bg-surface-inset p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h3 className="ui m-0 text-base font-semibold text-fg">Variant {detail ? detail.trial.ordinal : trialId.slice(0, 8)}</h3>
        <Link href={labHref(params, { view: "variants", trial: undefined })} scroll={false} className={buttonClass({ size: "sm" })}>Close</Link>
      </div>
      {detail ? (
        <div className="mt-3 flex flex-col gap-4 text-sm">
          <Facts items={[
            ...Object.entries(detail.trial.parameters).map(([key, value]) => ({ label: codeWords(key), value: settingValue(value) })),
            { label: "Outcome", value: detail.trial.outcome === "EVALUATED" ? "Tested" : codeWords(detail.trial.outcome) },
            { label: "Chosen as candidate", value: detail.trial.frozen_rank === null ? "No" : `Yes, rank ${detail.trial.frozen_rank}` },
            { label: "Holdout test", value: detail.trial.candidate_state ? codeWords(detail.trial.candidate_state) : "Not tested" },
          ]} />
          <DataTable caption="Stored results, before costs" ariaLabel="Search metrics" className="mb-0">
            <thead><tr><th scope="col">Result</th><th scope="col" className="r">Value</th><th scope="col" className="r">Exact stored value</th></tr></thead>
            <tbody>
              {resultRows(detail.trial.metrics).length ? resultRows(detail.trial.metrics).map(([key, value]) => (
                <tr key={key}><th scope="row" title={key}>{metricLabel(key)}</th><td className="r"><MetricValue name={key} value={value} /></td><td className="r num">{value ?? <Missing>Not available</Missing>}</td></tr>
              )) : <tr><td colSpan={3}>{detail.trial.metrics.reason ? `Not tested: ${detail.trial.metrics.reason}` : "No result is stored."}</td></tr>}
            </tbody>
          </DataTable>
          {detail.rerun_lags.length ? (
            <DataTable caption="Exact recalculation, by delay between signal and order" ariaLabel="Exact recalculation" className="mb-0">
              <thead>
                <tr>
                  <th scope="col">Delay</th><th scope="col">Agrees with the search</th><th scope="col" className="r">Bars held differently</th><th scope="col" className="r">Trades different</th>
                  {COLUMNS.map((key) => <th key={key} scope="col" className="r">{metricLabel(key)}</th>)}
                </tr>
              </thead>
              <tbody>
                {detail.rerun_lags.map((lag) => (
                  <tr key={lag.lag_micros}>
                    <th scope="row">{lagText(lag.lag_micros)}</th><td title={lag.reconciliation}>{codeWords(lag.reconciliation)}</td>
                    <td className="r num">{lag.held_divergence_bars ?? <Missing>Not available</Missing>}</td><td className="r num">{lag.trade_count_divergence ?? <Missing>Not available</Missing>}</td>
                    {COLUMNS.map((key) => <td key={key} className="r"><MetricValue name={key} value={lag.metrics[key]} /></td>)}
                  </tr>
                ))}
              </tbody>
            </DataTable>
          ) : <p className="ui m-0 text-fg-muted">This variant was not recalculated exactly: its results come from the fast search only.</p>}
          {detail.candidate_states.length ? (
            <DataTable caption="Recorded decisions" ariaLabel="Recorded decisions" className="mb-0">
              <thead><tr><th scope="col">When</th><th scope="col">State</th><th scope="col">Reasons</th></tr></thead>
              <tbody>{detail.candidate_states.map((state) => (
                <tr key={state.evidence_hash}><td><When value={state.recorded_at} /></td><td><StatusPill status={state.state} label={codeWords(state.state)} /></td><td><Reasons codes={state.reasons} /></td></tr>
              ))}</tbody>
            </DataTable>
          ) : null}
          <nav aria-label="Next steps for this variant" className="flex flex-wrap gap-2">
            <a href={candidateHref(studyId, detail.trial.trial_id, context)} className={buttonClass({ size: "sm" })}>Review candidate, risk and paper</a>
            <a href={`/terminal?${terminalQuery({ ...context, paperStudy: studyId, paperTrial: detail.trial.trial_id })}#validation`} className={buttonClass({ size: "sm" })}>Validation status</a>
          </nav>
          <TechnicalDetails summary="Identities">
            <dl className="ui m-0 grid gap-1.5">
              {([["Variant", detail.trial.trial_id], ["Settings hash", detail.trial.trial_content_hash], ["Result hash", detail.trial.result_content_hash],
                ["Calculation", detail.trial.numeric_tier], ["Cost rules", detail.trial.cost_policy_slot]] as const).map(([label, value]) => (
                <div key={label} className="flex flex-wrap gap-x-2"><dt className="ui text-fg-subtle">{label}:</dt><dd className="ui m-0 min-w-0">{value ? <code className="break-all">{value}</code> : <Missing />}</dd></div>
              ))}
              <div className="flex flex-wrap gap-x-2"><dt className="ui text-fg-subtle">Result produced:</dt><dd className="ui m-0"><When value={detail.trial.produced_at} /></dd></div>
            </dl>
          </TechnicalDetails>
        </div>
      ) : <StateNotice title="This variant could not be read" tone="warning" className="mt-3">{stateText(result)}</StateNotice>}
    </article>
  );
}
