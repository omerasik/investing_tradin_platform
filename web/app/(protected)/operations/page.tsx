import React from "react";
import Link from "next/link";
import { getCommandCenterEvidence, getSreEvidence, getWorkspaceContext, unreadText } from "../../lib/data-access";
import type { SreOverview } from "../../operator-contracts";
import { Facts, Missing, When } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { StopState } from "../../components/paper-risk-strip";
import { ProvenancePanel } from "../../components/provenance-panel";
import { StatusPill } from "../../components/ui/badge";
import { Panel, StateNotice } from "../../components/ui/panel";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { emergencyStop, stopWords, type EmergencyStop } from "../../lib/emergency-stop";
import { formatShare } from "../../lib/format-decimal";
import { codeWords } from "../../lib/status-language";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Operations");
export const dynamic = "force-dynamic";

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/** The parts a check can name, with the words the server looks for in its name. */
const PARTS: [name: string, words: string[]][] = [
  ["database", ["postgres", "database"]], ["data provider", ["provider"]], ["data import", ["ingestion"]], ["datasets", ["dataset"]],
  ["features", ["feature"]], ["research jobs", ["research", "strategy"]], ["signals", ["signal"]], ["risk", ["risk"]],
  ["reconciliation", ["reconciliation"]],
];

/** A record that is an audit entry opens there. Any other reference is shown as recorded. */
function Reference({ value }: { value: string }) {
  return UUID.test(value)
    ? <Link href={`/audit?selected=${encodeURIComponent(value)}`} className="text-accent-fg hover:underline" title={value}>Audit entry</Link>
    : <span className="break-all">{value}</span>;
}

function length(seconds: number): string {
  for (const [unit, size] of [["day", 86400], ["hour", 3600], ["minute", 60]] as const) {
    if (seconds >= size && seconds % size === 0) return seconds === size ? `1 ${unit}` : `${seconds / size} ${unit}s`;
  }
  return `${seconds} seconds`;
}

function Health({ status }: { status: string }) {
  return <StatusPill status={status} {...(status === "DEGRADED" ? { label: "Works with problems", tone: "warning" as const } : status === "UNAVAILABLE" ? { label: "Does not work", tone: "negative" as const } : {})} />;
}

function Overview({ data, incident }: { data: SreOverview; incident?: string }) {
  const open = data.incidents.filter((item) => item.status !== "RESOLVED").length;
  const failing = data.dependencies.filter((item) => item.status !== "HEALTHY").length;
  const names = data.dependencies.map((item) => item.dependency.toLowerCase());
  const unchecked = PARTS.filter(([, words]) => !names.some((name) => words.some((word) => name.includes(word)))).map(([name]) => name);
  return (
    <>
      <section aria-label="Summary" className="ui mb-5 rounded-lg border border-line bg-surface px-5 py-4">
        <Facts items={[
          { label: "Open incidents", value: data.incidents.length ? open : "None recorded" },
          { label: "Services with problems", value: data.dependencies.length ? `${failing} of ${data.dependencies.length} checked` : <Missing>Nothing checked yet</Missing> },
          { label: "Newest recovery drill", value: data.failure_drills[0] ? <StatusPill status={data.failure_drills[0].passed ? "PASSED" : "FAILED"} /> : <Missing>No drill recorded</Missing> },
          { label: "Newest backup test", value: data.backup_restore_status === "UNAVAILABLE" ? <Missing>No test recorded</Missing> : <StatusPill status={data.backup_restore_status} /> },
          { label: "Service", value: `${data.subsystem}, version ${data.version}` },
          { label: "Runs in", value: <span title={`${data.environment}, ${data.deployment_status}`}>{data.environment === "CI" ? "Automatic tests" : codeWords(data.environment)}</span> },
        ]} />
      </section>

      <Panel title="Services" className="mb-5" description="The newest check of each service this platform depends on.">
        {data.dependencies.length ? (
          <DataTable caption="Services" captionHidden ariaLabel="Services" className="mb-0">
            <thead><tr><th scope="col">Service</th><th scope="col">State</th><th scope="col" className="r">Answer time</th><th scope="col">Checked</th><th scope="col">Reason</th></tr></thead>
            <tbody>
              {data.dependencies.map((item) => (
                <tr key={item.dependency}>
                  <th scope="row">{item.dependency}</th>
                  <td><Health status={item.status} /></td>
                  <td className="r num">{item.latency_ms === null ? <Missing>Not measured</Missing> : `${item.latency_ms} ms`}</td>
                  <td><When value={item.checked_at} /></td>
                  <td>{item.reason ?? <Missing>None given</Missing>}</td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        ) : <p className="ui m-0 text-sm text-fg-muted">No service has been checked yet, so nothing is known about them.</p>}
        {unchecked.length ? <p className="ui m-0 mt-3 text-sm text-fg-muted">No check is recorded for: {unchecked.join(", ")}.</p> : null}
      </Panel>

      <Panel title="Targets" className="mb-5" description="A target is what the service should reach. Only the measured value shows what it did reach.">
        {data.slos.length ? (
          <DataTable caption="Targets and measured values" captionHidden ariaLabel="Targets and measured values" className="mb-0">
            <thead><tr><th scope="col">What is measured</th><th scope="col" className="r">Target</th><th scope="col" className="r">Measured</th><th scope="col">Period</th></tr></thead>
            <tbody>
              {data.slos.map((item) => (
                <tr key={item.slo_policy_version_id}>
                  <th scope="row">{item.name}<span className="block text-xs font-normal text-fg-muted">{item.indicator}, over {length(item.window_seconds)}</span></th>
                  <td className="r num" title={item.target}>{formatShare(item.target) ?? item.target}</td>
                  <td className="r num" title={[item.measured_value, item.measured_state, item.claim_status].filter(Boolean).join(", ")}>
                    {item.measured_value === null ? <Missing>Not measured</Missing> : formatShare(item.measured_value) ?? item.measured_value}
                    {item.measured_state === "INSUFFICIENT_BASELINE" ? <span className="block text-xs text-warning-fg">Too little data to judge</span> : null}
                  </td>
                  <td>{item.window_start && item.window_end ? <><When value={item.window_start} /> to <When value={item.window_end} /></> : <Missing>None</Missing>}</td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        ) : <p className="ui m-0 text-sm text-fg-muted">No target is recorded yet.</p>}
      </Panel>

      <Panel title="Incidents" className="mb-5" description="Problems that were recorded, newest first.">
        {data.incidents.length ? (
          <DataTable caption="Incidents" captionHidden ariaLabel="Incidents" className="mb-0">
            <thead><tr><th scope="col">What happened</th><th scope="col">State</th><th scope="col">Opened</th><th scope="col">Seen by a person</th><th scope="col">Solved</th><th scope="col">Instructions</th></tr></thead>
            <tbody>
              {data.incidents.map((item) => (
                <tr key={item.incident_id} aria-current={item.incident_id === incident ? "true" : undefined} className={item.incident_id === incident ? "bg-accent-soft" : undefined}>
                  <th scope="row" className="min-w-56" title={item.subsystem}>{codeWords(item.subsystem)}<span className="block break-words text-xs font-normal text-fg-muted">{item.reason}</span></th>
                  <td>
                    <StatusPill status={item.status} label={item.status === "RESOLVED" ? "Solved" : "Open"} tone={item.status === "RESOLVED" ? "positive" : "negative"} />
                    <span className="block text-xs text-fg-muted" title={item.severity}>{item.severity === "CRITICAL" ? "Critical" : "Warning"}</span>
                  </td>
                  <td><When value={item.opened_at} /></td>
                  <td><When value={item.acknowledged_at} missing="Not recorded" /></td>
                  <td><When value={item.resolved_at} missing="Not yet" /></td>
                  <td className="min-w-32"><Reference value={item.evidence_reference} /></td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        ) : <p className="ui m-0 text-sm text-fg-muted">No incident is recorded. That alone does not prove that everything works.</p>}
      </Panel>

      <Panel title="Recovery drills" description="Tests that cause a failure on purpose and watch the protection. They are not proof of how a real outage would go.">
        {data.failure_drills.length ? (
          <DataTable caption="Recovery drills" captionHidden ariaLabel="Recovery drills" className="mb-0">
            <thead><tr><th scope="col">Failure</th><th scope="col">Result</th><th scope="col">Expected protection</th><th scope="col">What happened</th><th scope="col">Finished</th><th scope="col">Record</th></tr></thead>
            <tbody>
              {data.failure_drills.map((item) => (
                <tr key={item.drill_run_id}>
                  <th scope="row" title={item.scenario}>{codeWords(item.scenario)}</th>
                  <td><StatusPill status={item.passed ? "PASSED" : "FAILED"} /></td>
                  <td className="min-w-40">{codeWords(item.expected_protection)}</td>
                  <td className="min-w-40">{codeWords(item.observed_protection)}</td>
                  <td><When value={item.completed_at} /></td>
                  <td className="min-w-32"><Reference value={item.evidence_reference} /></td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        ) : <p className="ui m-0 text-sm text-fg-muted">No drill is recorded yet, so recovery from a failure or a backup has not been shown to work.</p>}
      </Panel>
    </>
  );
}

/** What is stopped now, from the log that paper decisions obey. */
function Stops({ stop }: { stop: EmergencyStop }) {
  return (
    <Panel title="Emergency stop" id="stop" className="mb-5" actions={<StopState stop={stop} />}
      description="Stops new paper orders at once. This page shows it and cannot switch it.">
      {stop.state === "on" ? (
        <DataTable caption="Active stops" captionHidden ariaLabel="Active stops" className="mb-0">
          <thead><tr><th scope="col">What is stopped</th><th scope="col">Switched on</th><th scope="col">By</th></tr></thead>
          <tbody>{stop.stops.map((item) => (
            <tr key={item.scope}><th scope="row" title={item.scope}>{stopWords(item.scope)}</th><td><When value={item.switchedOnAt} /></td><td>{item.actor}</td></tr>
          ))}</tbody>
        </DataTable>
      ) : (
        <p className="ui m-0 text-sm text-fg-muted">{stop.state === "off" ? "No stop is active. New paper orders still have to pass the risk checks." : "It is not known whether a stop is active."}</p>
      )}
    </Panel>
  );
}

/** Whether the services behind the platform work: checks, targets, incidents and drills. Read-only. */
export default async function OperationsPage({ searchParams }: { searchParams?: Promise<{ incident?: string }> }) {
  const incident = (await searchParams)?.incident?.trim() || undefined;
  const ctx = await getWorkspaceContext();
  const [command, result] = await Promise.all([getCommandCenterEvidence(ctx), getSreEvidence(ctx)]);
  const data = result.state === "AVAILABLE" ? result.value : undefined;
  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Operations" subtitle="Whether the services behind the platform work, and what happened when they did not." asOf={ctx.evidenceTime} />
      <Stops stop={emergencyStop(command)} />
      {data ? <Overview data={data} incident={incident} />
        : result.state === "EMPTY" ? <StateNotice title="No service is recorded yet">Checks, targets and incidents appear here once a service is registered.</StateNotice>
          : <StateNotice tone="warning" title="The state of the services could not be read">{unreadText(result)} It is not known whether they work.</StateNotice>}
      <ProvenancePanel source="PostgreSQL: kill_switch_events; sre_service_versions and its checks, targets, incidents and drills" recordId={data?.service_version_id} version={data?.version} asOf={ctx.evidenceTime}
        limitations={["Read-only: incidents, drills and the emergency stop cannot be changed here.", "Measured values and drills are engineering evidence, not a promise about production."]} />
    </div>
  );
}
