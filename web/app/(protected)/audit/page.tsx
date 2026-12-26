import React from "react";
import { getAlertsEvidence, getAuditEventDetail, getAuditEventDiscovery, getWorkspaceContext, unreadText } from "../../lib/data-access";
import type { AuditEvent } from "../../lib/data-access";
import { BrowseLayout, BrowseList, chosen, Facts, hrefWith, RecordSection, RecordView, When } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { FILTER_FIELD, FILTER_INPUT, FILTER_LABEL, FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { SearchField } from "../../components/search-field";
import { StatusPill } from "../../components/ui/badge";
import { Panel, StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { codeWords } from "../../lib/status-language";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Audit log");
export const dynamic = "force-dynamic";

/** An event name as words: "audit.event.created" and "sec_edgar_filing_ingested" are both written with separators. */
const eventWords = (type: string) => codeWords(type.replaceAll(".", "_"));
const valueText = (value: unknown) => typeof value === "string" ? value : JSON.stringify(value);

function EventRecord({ event }: { event: AuditEvent }) {
  const details = Object.entries(event.payload);
  return (
    <RecordView label="Selected entry" title={eventWords(event.event_type)} note={<>Recorded as <code>{event.event_type}</code>.</>}>
      <Facts items={[{ label: "When", value: <When value={event.occurred_at} /> }, { label: "By", value: event.actor }]} />
      <RecordSection title="What was recorded">
        {details.length ? (
          <dl className="ui m-0 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[minmax(160px,auto)_minmax(0,1fr)]">
            {details.map(([key, value]) => (
              <React.Fragment key={key}>
                <dt className="ui text-fg-muted" title={key}>{codeWords(key)}</dt>
                <dd className="ui m-0 min-w-0 break-all text-fg">{valueText(value)}</dd>
              </React.Fragment>
            ))}
          </dl>
        ) : <p className="ui m-0 text-sm text-fg-muted">No further detail was recorded.</p>}
      </RecordSection>
      <TechnicalDetails><p className="ui m-0">Entry <code className="break-all">{event.event_id}</code></p></TechnicalDetails>
    </RecordView>
  );
}

/** What was done, by whom and when, and the alerts that wait for a person. Read-only. */
export default async function AuditPage({ searchParams }: {
  searchParams?: Promise<{ event_type?: string; actor?: string; start?: string; end?: string; selected?: string; offset?: string; limit?: string }>;
}) {
  const params = (await searchParams) ?? {};
  const filters = { event_type: chosen(params.event_type), actor: chosen(params.actor), start: chosen(params.start), end: chosen(params.end) };
  const filtered = Object.values(filters).some(Boolean);
  const offset = Math.max(0, Number(params.offset ?? 0) || 0);
  const limit = Number(params.limit ?? 20) || 20;
  const selectedId = chosen(params.selected);

  const ctx = await getWorkspaceContext();
  const [result, alertsResult, detail] = await Promise.all([
    getAuditEventDiscovery(ctx, { ...filters, limit, offset }), getAlertsEvidence(ctx), selectedId ? getAuditEventDetail(ctx, selectedId) : undefined,
  ]);
  const page = result.state === "AVAILABLE" ? result.value : undefined;
  const alerts = alertsResult.state === "AVAILABLE" ? alertsResult.value : undefined;
  const selected = detail ? (detail.state === "AVAILABLE" ? detail.value : undefined) : page?.items[0];

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Audit log" asOf={ctx.evidenceTime}
        subtitle="What was done, by whom and when. Entries are only ever added: nothing here can change or remove one." />

      <FilterBar resetHref="/audit" ariaLabel="Filter entries">
        <SearchField id="audit-event-type-search" name="event_type" defaultValue={filters.event_type ?? ""} placeholder="Exact name" label="Event" />
        <SearchField id="audit-actor-search" name="actor" defaultValue={filters.actor ?? ""} placeholder="Exact name" label="By" />
        {[["start", "From (UTC)"], ["end", "To (UTC)"]].map(([name, label]) => (
          <div key={name} className={FILTER_FIELD}>
            <label htmlFor={`audit-${name}`} className={FILTER_LABEL}>{label}</label>
            <input id={`audit-${name}`} name={name} type="date" defaultValue={filters[name as "start" | "end"] ?? ""} className={FILTER_INPUT} />
          </div>
        ))}
      </FilterBar>

      <BrowseLayout list={
        <BrowseList title="Entries" selectedId={selected?.event_id}
          items={(page?.items ?? []).map((item) => ({
            id: item.event_id, title: eventWords(item.event_type), note: item.actor, label: `${eventWords(item.event_type)}, ${item.occurred_at}`,
            href: hrefWith("/audit", { ...filters, offset: offset ? String(offset) : undefined, selected: item.event_id }), aside: <When value={item.occurred_at} dateOnly />,
          }))}
          empty={!page ? "The entries could not be read." : filtered ? "No entry matches these filters." : "No entry is recorded yet."}
          footer={page && (page.page.has_more || page.page.offset > 0) ? (
            <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more} basePath="/audit" searchParams={filters} />
          ) : undefined} />
      }>
        {selected ? <EventRecord event={selected} />
          : detail ? <StateNotice tone="warning" title="This entry could not be read">{unreadText(detail)} Choose another one from the list.</StateNotice>
            : page ? <StateNotice title={filtered ? "Nothing to show" : "No entry is recorded yet"}>{filtered ? "Event and name must match exactly. Change or reset the filters." : "This does not mean that nothing happened, only that nothing was written to this log."}</StateNotice>
              : <StateNotice tone="warning" title="The audit log could not be read">{unreadText(result)}</StateNotice>}
      </BrowseLayout>

      <Panel title="Alerts" id="alerts" className="mt-5" description="Problems the platform noticed by itself. An alert is not an entry of the log.">
        {alerts?.length ? (
          <DataTable caption="Alerts" captionHidden ariaLabel="Alerts" className="mb-0">
            <thead><tr><th scope="col">Problem</th><th scope="col">Concerns</th><th scope="col">State</th><th scope="col">Noticed</th></tr></thead>
            <tbody>
              {alerts.map((item) => (
                <tr key={item.alert_id} title={`Alert ${item.alert_id}`}>
                  <th scope="row" title={item.code}>{codeWords(item.code)}<span className="block text-xs font-normal text-fg-muted">{codeWords(item.severity)}</span></th>
                  <td className="break-all">{item.resource}</td>
                  <td><StatusPill status={item.status} label={codeWords(item.status)} tone={item.severity === "CRITICAL" ? "negative" : "warning"} /></td>
                  <td><When value={item.created_at} /></td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        ) : alerts ? <p className="ui m-0 text-sm text-fg-muted">No alert is open.</p>
          : <StateNotice title="The alerts could not be read">{unreadText(alertsResult)} It is not known whether one is open.</StateNotice>}
      </Panel>

      <ProvenancePanel source={page?.audit_authority ?? "Audit log"} recordId={selected?.event_id} asOf={ctx.evidenceTime}
        limitations={[...(page ? [page.immutability_guarantee] : []), "Values that look like a secret are removed before they leave the server."]} />
    </div>
  );
}
