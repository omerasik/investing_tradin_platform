import React from "react";
import Link from "next/link";
import { getDailySummary, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { Missing, When } from "../../components/browse";
import { Overview } from "../../components/overview/overview";
import { DataTable } from "../../components/data-table";
import { ProvenancePanel } from "../../components/provenance-panel";
import { StatusPill } from "../../components/ui/badge";
import { buttonClass } from "../../components/ui/button";
import { Panel, StateNotice } from "../../components/ui/panel";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { DATA_AGE_TEXT, RECORDED_TEXT, ageText, attentionText, neighbours } from "../../lib/daily-summary";
import { readableTimestamp } from "../../lib/format-decimal";
import type { DailySummary } from "../../operator-contracts";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Overview");
export const dynamic = "force-dynamic";

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const dayText = (day: string) => (readableTimestamp(`${day}T00:00:00Z`)?.text ?? day).split(",")[0];

function DayLinks({ summary }: { summary: DailySummary }) {
  const { earlier, later } = neighbours(summary);
  return (
    <nav aria-label="Day" className="ui mb-5 flex flex-wrap items-center gap-2 text-sm">
      <Link href={`/summary?day=${earlier}`} className={buttonClass()}>Day before</Link>
      <strong className="px-1">{summary.current ? `Today, ${dayText(summary.day)}` : dayText(summary.day)} (UTC)</strong>
      {later ? <Link href={`/summary?day=${later}`} className={buttonClass()}>Day after</Link> : null}
      {summary.current ? null : <Link href="/summary" className={buttonClass()}>Today</Link>}
    </nav>
  );
}

function Attention({ summary }: { summary: DailySummary }) {
  const items = summary.attention;
  return (
    <Panel title="Needs attention" id="attention" className="mb-5" description="Problems that are open right now. An entry leaves the list once its record says that it is solved.">
      {items === null ? <p className="ui m-0 text-sm text-fg-muted">Only today&apos;s summary has this list. What was open on an earlier day is not reconstructed.</p>
        : items.length === 0 ? <p className="ui m-0 text-sm text-fg-muted">Nothing is open.</p> : (
          <ul aria-label="Open problems" className="ui m-0 list-none divide-y divide-line-subtle p-0">
            {items.map((item) => {
              const words = attentionText(item);
              const serious = item.severity === "CRITICAL";
              return (
                <li key={item.key} data-attention={item.kind} className="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-4 gap-y-0.5 py-3 first:pt-0 last:pb-0">
                  <span className="min-w-0 font-medium">{words.href === "/summary" ? words.title : <Link href={words.href} className="text-accent-fg">{words.title}</Link>}</span>
                  <StatusPill status={item.severity} label={serious ? "Serious" : "Warning"} tone={serious ? "negative" : "warning"} className="text-xs" />
                  <span className="col-span-2 min-w-0 break-words text-sm" title={item.subject}>{words.detail}</span>
                  <span className="col-span-2 min-w-0 text-xs text-fg-muted">Since <When value={item.since} />. {item.count > 1 ? "Newest record" : "Record"} <code className="break-all" title={`Table ${item.evidence_table}`}>{item.evidence_id}</code></span>
                </li>
              );
            })}
          </ul>
        )}
    </Panel>
  );
}

function DataAge({ summary }: { summary: DailySummary }) {
  return (
    <Panel title="How old the data is" id="data-age" className="mb-5" description="The age alone. No limit is set, so nothing here is marked as too old.">
      <DataTable caption="Age of the data" captionHidden ariaLabel="Age of the data" className="mb-0">
        <thead><tr><th scope="col">Data</th><th scope="col">{summary.current ? "Age" : "Age at the end of the day"}</th><th scope="col">Newest record</th><th scope="col">Speaks up to</th></tr></thead>
        <tbody>{summary.data_age.map((item) => {
          const words = DATA_AGE_TEXT[item.id] ?? { label: item.id, href: "/markets" };
          const at = summary.current ? summary.as_of : `${neighbours(summary).later}T00:00:00Z`;
          return (
            <tr key={item.id}>
              <th scope="row"><Link href={words.href} className="text-accent-fg">{words.label}</Link></th>
              <td className="whitespace-nowrap">{item.recorded_at ? ageText(item.recorded_at, at) ?? <Missing>Unknown</Missing> : <Missing>None</Missing>}</td>
              <td title={item.evidence_id ? `${item.evidence_table} ${item.evidence_id}` : undefined}><When value={item.recorded_at} missing="None recorded" /></td>
              <td><When value={item.covers_until} missing="Not stated" /></td>
            </tr>
          );
        })}</tbody>
      </DataTable>
    </Panel>
  );
}

function Recorded({ summary }: { summary: DailySummary }) {
  const written = summary.recorded.filter((item) => item.count > 0);
  const nothing = summary.recorded.filter((item) => item.count === 0).map((item) => (RECORDED_TEXT[item.id]?.label ?? item.id).toLowerCase());
  return (
    <Panel title={summary.current ? "Recorded today" : "Recorded on this day"} id="recorded" description="Counted by the time the platform stored each record.">
      {written.length ? (
        <dl className="ui m-0 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3 xl:grid-cols-4">
          {written.map((item) => {
            const words = RECORDED_TEXT[item.id] ?? { label: item.id };
            return (
              <div key={item.id} className="flex min-w-0 flex-col-reverse">
                <dt className="ui text-xs text-fg-muted">{words.href ? <Link href={words.href} className="text-accent-fg">{words.label}</Link> : words.label}</dt>
                <dd className="ui num m-0 text-xl font-semibold text-fg">{item.count.toLocaleString("en-US")}</dd>
              </div>
            );
          })}
        </dl>
      ) : <p className="ui m-0 text-sm text-fg-muted">Nothing was recorded.</p>}
      {written.length && nothing.length ? <p className="ui m-0 mt-4 text-sm text-fg-muted">None of these: {nothing.join(", ")}.</p> : null}
    </Panel>
  );
}

/** Where the work stands today, what needs a person, how old the data is and what one day recorded. Read-only and derived from stored records. */
export default async function SummaryPage({ searchParams }: { searchParams?: Promise<{ day?: string }> }) {
  const asked = (await searchParams)?.day?.trim();
  const ctx = await getWorkspaceContext();
  const valid = !asked || DAY.test(asked);
  const result = valid ? await getDailySummary(ctx, asked) : undefined;
  const summary = result?.state === "AVAILABLE" ? result.value : undefined;
  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Overview" asOf={summary?.as_of ?? ctx.evidenceTime}
        subtitle="Where your work stands, what needs you, how old the data is, and what the platform recorded." />
      {!asked ? <Overview ctx={ctx} /> : null}
      {summary ? <><DayLinks summary={summary} /><Attention summary={summary} /><DataAge summary={summary} /><Recorded summary={summary} /></>
        : <StateNotice tone="warning" title={valid ? "The summary could not be read" : "That is not a day"}>
            {result ? <>{unreadText(result)} It is not known whether something needs you.</> : "Write the day as year, month and day, for example 2026-12-23."}{" "}
            {asked ? <Link href="/summary" className="text-accent-fg">Open today</Link> : null}
          </StateNotice>}
      <ProvenancePanel source="PostgreSQL: stops, incidents, jobs, data checks, alerts and the stored records" version={summary?.version} asOf={summary?.as_of ?? ctx.evidenceTime}
        limitations={["Read-only: an alert cannot be closed here.", "Nothing is sent. The list is worked out again each time the page opens, so a restart repeats nothing."]} />
    </div>
  );
}
