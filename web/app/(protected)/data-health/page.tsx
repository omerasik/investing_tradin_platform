import React from "react";
import {
  getCadenceEvidence, getDataHealthAssessmentDetail, getDataHealthAssessments, getDataHealthEvidence, getWorkspaceContext, unreadText,
} from "../../lib/data-access";
import type { DataHealthAssessment } from "../../operator-contracts";
import { BrowseLayout, BrowseList, chosen, Facts, hrefWith, Missing, OriginBadge, RecordSection, RecordView, When } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { StatusPill } from "../../components/ui/badge";
import { Panel, StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { actionWords, checkWords, HEALTH_ACTIONS } from "../../lib/data-language";
import { codeWords, type Tone } from "../../lib/status-language";

export const dynamic = "force-dynamic";

const SCOPES = [
  { value: "INSTRUMENT", label: "One instrument" }, { value: "STRATEGY", label: "One strategy" },
  { value: "ASSET_CLASS", label: "An asset class" }, { value: "GLOBAL", label: "Everything" },
];
const PAGE_SIZE = 50;

function Action({ code }: { code: string }) {
  const tone: Tone = code === "INFO" ? "neutral" : code === "WARN" || code === "DEGRADE_CONFIDENCE" ? "warning" : "negative";
  return <StatusPill status={code} label={actionWords(code).label} tone={tone} />;
}

/** What a check found: the recorded values in words. The full record stays in the tooltip. */
function Detail({ detail }: { detail: Record<string, unknown> }) {
  const entries = Object.entries(detail);
  if (entries.length === 0) return <Missing>No detail</Missing>;
  return (
    <span className="break-words" title={JSON.stringify(detail)}>
      {entries.map(([key, value]) => `${codeWords(key)}: ${typeof value === "string" ? value.replaceAll("_", " ") : JSON.stringify(value)}`).join(", ")}
    </span>
  );
}

/** A check of everything is recorded for "*". */
function subject(check: DataHealthAssessment): string {
  return check.scope_value === "*" ? "All stored data" : check.scope_value;
}

function outcome(check: DataHealthAssessment): string {
  if (check.blocking) return "This data cannot be used until it is repaired";
  return check.findings.length ? "Problems were found, but none stops the data from being used" : "No problem was found";
}

function CheckRecord({ check }: { check: DataHealthAssessment }) {
  return (
    <RecordView label="Selected check" title={subject(check)} note={`${outcome(check)}.`}
      badges={<><Action code={check.max_action} /><OriginBadge classification={check.evidence_classification} syntheticFlag={check.synthetic_demo} /></>}>
      <Facts items={[
        { label: "Checked", value: <When value={check.evaluated_at} /> },
        { label: "Applies to", value: SCOPES.find((scope) => scope.value === check.scope_type)?.label ?? codeWords(check.scope_type) },
        { label: "Data version", value: check.dataset_version ?? <Missing>No stored dataset</Missing> },
        { label: "Bar length", value: check.interval || undefined },
        { label: "Period from", value: <When value={check.expected_start} /> },
        { label: "Period to", value: <When value={check.expected_end} /> },
      ]} />
      <RecordSection title="What was found">
        {check.findings.length ? (
          <DataTable caption="What was found" captionHidden ariaLabel="What was found" className="mb-0">
            <thead><tr><th scope="col">Problem</th><th scope="col">Effect</th><th scope="col">Data time (UTC)</th><th scope="col">Detail</th></tr></thead>
            <tbody>
              {check.findings.map((finding) => (
                <tr key={finding.finding_id}>
                  <th scope="row" className="min-w-48" title={finding.check_type}>{checkWords(finding.check_type)}</th>
                  <td><Action code={finding.action} /></td>
                  <td><When value={finding.observed_at} missing="Whole period" /></td>
                  <td className="min-w-48"><Detail detail={finding.detail} /></td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        ) : <p className="ui m-0 text-fg-muted">This check recorded no problem. It covers only the period above.</p>}
      </RecordSection>
      <TechnicalDetails>
        <dl className="ui m-0 grid gap-1.5">
          {[["Check", check.assessment_id], ["Dataset", check.dataset_version_id ?? "none"], ["Rules", check.policy_version], ["Fingerprint", check.content_hash]].map(([label, value]) => (
            <div key={label} className="flex flex-wrap gap-x-2"><dt className="ui text-fg-subtle">{label}:</dt><dd className="ui m-0 min-w-0 break-all"><code>{value}</code></dd></div>
          ))}
        </dl>
      </TechnicalDetails>
    </RecordView>
  );
}

/** Whether the stored data can be used: every recorded check and what it found. Read-only; no check can be switched off. */
export default async function DataQualityPage({ searchParams }: {
  searchParams?: Promise<{ scope_type?: string; max_action?: string; blocking?: string; check?: string; offset?: string }>;
}) {
  const params = (await searchParams) ?? {};
  const scope = SCOPES.find((item) => item.value === params.scope_type)?.value;
  const action = HEALTH_ACTIONS.find((item) => item.code === params.max_action)?.code;
  const stops = params.blocking === "true" || params.blocking === "false" ? params.blocking : undefined;
  const checkId = chosen(params.check);
  const offset = Math.max(0, Number(params.offset ?? 0) || 0);
  const filtered = Boolean(scope || action || stops);

  const ctx = await getWorkspaceContext();
  const [health, cadence, result, allResult, detail] = await Promise.all([
    getDataHealthEvidence(ctx), getCadenceEvidence(ctx),
    getDataHealthAssessments(ctx, { scope_type: scope, max_action: action, blocking: stops ? stops === "true" : undefined, limit: PAGE_SIZE, offset }),
    // The totals describe every check, also while a filter narrows the list.
    filtered ? getDataHealthAssessments(ctx, { limit: 1 }) : undefined,
    checkId ? getDataHealthAssessmentDetail(ctx, checkId) : undefined,
  ]);
  const page = result.state === "AVAILABLE" ? result.value : undefined;
  const totals = allResult ? (allResult.state === "AVAILABLE" ? allResult.value : undefined) : page;
  const selected = detail ? (detail.state === "AVAILABLE" ? detail.value : undefined) : page?.items[0];
  const provider = health.state === "AVAILABLE" ? health.value : undefined;
  const schedule = cadence.state === "AVAILABLE" ? cadence.value[0] : undefined;
  const filters = { scope_type: scope, max_action: action, blocking: stops };

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Data quality" asOf={ctx.evidenceTime}
        subtitle="Checks of the stored data for missing, repeated and impossible values. Data that fails a stopping check cannot be used until it is repaired. No check can be switched off here." />

      <section aria-label="Summary" className="ui mb-5 rounded-lg border border-line bg-surface px-5 py-4">
        {totals ? (
          <Facts items={[
            { label: "Checks recorded", value: totals.total_assessments.toLocaleString("en-US") },
            { label: "Checks that stop the data", value: totals.total_assessments === 0 ? "Nothing checked yet" : totals.blocking_count.toLocaleString("en-US") },
            { label: "Newest check shown", value: <When value={page?.items[0]?.evaluated_at} missing="None" /> },
          ]} />
        ) : <StateNotice tone="warning" title="The checks could not be read">{unreadText(result)} It is not known whether the data is good.</StateNotice>}
      </section>

      <FilterBar ariaLabel="Filter checks" resetHref="/data-health" groups={[
        { id: "filter-stops", name: "blocking", label: "Result", defaultValue: stops ?? "", options: [{ label: "All checks", value: "" }, { label: "Stops the data", value: "true" }, { label: "Does not stop it", value: "false" }] },
        { id: "filter-action", name: "max_action", label: "Effect", defaultValue: action ?? "", options: [{ label: "All effects", value: "" }, ...HEALTH_ACTIONS.map((item) => ({ label: item.label, value: item.code }))] },
        { id: "filter-scope", name: "scope_type", label: "Applies to", defaultValue: scope ?? "", options: [{ label: "Anything", value: "" }, ...SCOPES] },
      ]} />

      <BrowseLayout list={
        <BrowseList title="Checks" selectedId={selected?.assessment_id}
          items={(page?.items ?? []).map((check) => ({
            id: check.assessment_id, href: hrefWith("/data-health", { ...filters, offset: offset ? String(offset) : undefined, check: check.assessment_id }),
            title: subject(check), label: `${subject(check)}, ${actionWords(check.max_action).label}, checked ${check.evaluated_at}`,
            note: `${check.findings.length} ${check.findings.length === 1 ? "problem" : "problems"}`,
            aside: <><span className={check.blocking ? "block font-medium text-negative-fg" : "block"}>{actionWords(check.max_action).label}</span><When value={check.evaluated_at} dateOnly /></>,
          }))}
          empty={!page ? "The checks could not be read." : filtered ? "No check matches these filters." : "No check is recorded yet."}
          footer={page && (page.page.has_more || page.page.offset > 0) ? (
            <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more} basePath="/data-health" searchParams={filters} />
          ) : undefined} />
      }>
        {selected ? <CheckRecord check={selected} />
          : detail ? <StateNotice tone="warning" title="This check could not be read">{unreadText(detail)} Choose another one from the list.</StateNotice>
            : page ? <StateNotice title={filtered ? "Nothing to show" : "No check is recorded yet"}>{filtered ? "Change or reset the filters." : "It is not known yet whether the stored data is good."}</StateNotice>
              : <StateNotice tone="warning" title="Nothing can be shown">The list of checks could not be read.</StateNotice>}
      </BrowseLayout>

      <Panel title="Account returns import" className="mt-5" description="A separate source with the daily returns of an account. It is optional.">
        {provider || schedule ? (
          <Facts items={[
            { label: "Source", value: provider?.provider ?? schedule?.provider },
            { label: "Source state", value: provider ? <StatusPill status={provider.healthy ? "HEALTHY" : "BLOCKING"} label={provider.healthy ? "Working" : "Not working"} /> : <Missing>Could not be read</Missing> },
            { label: "Failures in a row", value: provider ? provider.consecutive_failures : <Missing>Could not be read</Missing> },
            { label: "Reason", value: provider ? provider.reason ?? <Missing>None recorded</Missing> : <Missing>Could not be read</Missing> },
            { label: "Last import", value: schedule ? <When value={schedule.last_successful_at} missing="Never" /> : <Missing>Could not be read</Missing> },
            { label: "Next import", value: schedule ? schedule.overdue ? "Overdue" : schedule.due ? "Due now" : "On schedule" : <Missing>Could not be read</Missing> },
          ]} />
        ) : <StateNotice title={health.state === "EXTERNAL_BLOCKED" && cadence.state === "EXTERNAL_BLOCKED" ? "No account returns source is set up" : "Nothing could be read about this source"}>{unreadText(health)}</StateNotice>}
      </Panel>

      <ProvenancePanel source="PostgreSQL: data_health_assessments and data_health_findings" version="data-health-v1" asOf={ctx.evidenceTime}
        limitations={["A check covers only the dataset and period it names.", "A newer check does not erase an older one, so both stay in the list."]} />
    </div>
  );
}
