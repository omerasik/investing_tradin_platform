import React from "react";
import Link from "next/link";
import {
  getCommandCenterEvidence, getExperimentDiscovery, getInstrumentDiscovery, getInvestmentThesisDiscovery, getPaperOrderDiscovery,
  getStrategyDiscovery, getWorkspaceContext, unreadText, type DiscoveryPage,
} from "../../lib/data-access";
import type { EvidenceResult, EvidenceState } from "../../operator-contracts";
import { When } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { ProvenancePanel } from "../../components/provenance-panel";
import { StatusPill } from "../../components/ui/badge";
import { Panel, StateNotice } from "../../components/ui/panel";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { codeWords, needsAttention, statusMeaning } from "../../lib/status-language";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("System status");
export const dynamic = "force-dynamic";

/** ``ok`` and ``blocked`` say what the two usual answers mean for this part. Any other state keeps its own words. */
type Part = { id: string; name: string; covers: string; ok?: string; blocked?: string; href?: string; link?: string };

/** The parts the server reports on. A part it reports without an entry here is still listed, under its own name. */
const GROUPS: { title: string; parts: Part[] }[] = [
  { title: "Data", parts: [
    { id: "provider-authorization", ok: "Registered", name: "Data source", covers: "A source is registered with its terms", href: "/markets", link: "Sources" },
    { id: "dataset", ok: "Stored", name: "Datasets", covers: "The newest stored dataset", href: "/markets", link: "Sources" },
    { id: "data-health", ok: "Passed", blocked: "Stopped by a check", name: "Data quality", covers: "Whether the newest check stops the data", href: "/data-health", link: "Quality" },
    { id: "features", ok: "Recorded", name: "Features", covers: "Calculated inputs of the strategies", href: "/features", link: "Features" },
    { id: "news", ok: "Allowed", blocked: "Waits for permission", name: "News", covers: "Permission to read news from a source", href: "/news", link: "News" },
  ] },
  { title: "Research", parts: [
    { id: "signals", ok: "Recorded", blocked: "The newest has expired", name: "Signals", covers: "The newest signal. It is never an order", href: "/signals", link: "Signals" },
    { id: "scorecard", ok: "Recorded", name: "Scorecards", covers: "The newest assessment of a strategy", href: "/scorecards", link: "Scorecards" },
    { id: "regime", ok: "Recorded", name: "Market conditions", covers: "The newest reading of the market", href: "/regimes", link: "Market conditions" },
    { id: "portfolio-construction", ok: "Recorded", name: "Allocation", covers: "The newest proposed split of the capital", href: "/portfolio", link: "Allocation" },
  ] },
  { title: "Running the platform", parts: [
    { id: "live-trading", name: "Live trading", covers: "Switched off in this version. It cannot be turned on" },
    { id: "database-authority", name: "Database", covers: "The chosen database. This is a setting, not a connection test" },
    { id: "operations", ok: "The newest is solved", blocked: "One is open", name: "Incidents", covers: "Whether the newest incident is still open", href: "/operations", link: "Operations" },
    { id: "critical-alerts", ok: "Watched", name: "Alerts", covers: "Serious problems that need a person", href: "/audit#alerts", link: "Alerts" },
    { id: "kill-switch", ok: "Off", blocked: "On", name: "Emergency stop", covers: "The switch that stops new paper orders", href: "/operations#stop", link: "Emergency stop" },
    { id: "recovery-reconciliation", name: "Reconciliation", covers: "Whether orders and records agree after a restart" },
    { id: "backup-restore", name: "Backup", covers: "Tests that bring back a backup", href: "/operations", link: "Operations" },
    { id: "ci-build", name: "Build checks", covers: "The automatic checks of this version" },
  ] },
];
const KNOWN = new Set(GROUPS.flatMap((group) => group.parts.map((part) => part.id)));

/** Live trading that is off is the intended state, not a missing part. */
const connected = (state: EvidenceState) => state.freshness !== "NO_CONFIGURED_SOURCE";
const counted = (state: EvidenceState) => connected(state) && state.id !== "live-trading";

function stateWords(state: EvidenceState, part: Part): string {
  const { kind, label } = statusMeaning(state.status);
  if (state.id === "live-trading") return "Off";
  return (state.status === "AVAILABLE" ? part.ok : kind === "blocked" ? part.blocked : kind === "unavailable" ? "Nothing recorded" : undefined) ?? label;
}

function State({ state, part }: { state: EvidenceState | undefined; part: Part }) {
  if (!state) return <span className="text-fg-subtle">Not reported</span>;
  if (!connected(state)) return <span className="text-fg-subtle" title={state.status}>Not connected</span>;
  return <StatusPill status={state.status} label={stateWords(state, part)} />;
}

/** The state of every part of the platform, with a way to the page that shows it in full. Read-only. */
export default async function SystemStatusPage() {
  const ctx = await getWorkspaceContext();
  const [command, instruments, strategies, experiments, theses, orders] = await Promise.all([
    getCommandCenterEvidence(ctx), getInstrumentDiscovery(ctx), getStrategyDiscovery(ctx), getExperimentDiscovery(ctx),
    getInvestmentThesisDiscovery(ctx), getPaperOrderDiscovery(ctx),
  ]);
  const overview = command.state === "AVAILABLE" ? command.value : undefined;
  const states = overview?.states ?? [];
  const byId = new Map(states.map((state) => [state.id, state]));
  const unlisted = states.filter((state) => !KNOWN.has(state.id));
  const groups = unlisted.length
    ? [...GROUPS, { title: "Other", parts: unlisted.map((state) => ({ id: state.id, name: codeWords(state.id.replaceAll("-", "_")), covers: state.limitations.join(" ") })) }]
    : GROUPS;
  const partOf = (state: EvidenceState): Part => groups.flatMap((group): Part[] => group.parts).find((part) => part.id === state.id) ?? { id: state.id, name: state.id, covers: "" };

  const reported = states.filter(counted);
  const working = reported.filter((state) => statusMeaning(state.status).kind === "ok").length;
  const attention = reported.filter((state) => needsAttention(state.status) || statusMeaning(state.status).kind === "blocked");

  // Counts are the first page each source returns ("20+" when more exist). An unread source shows its state, never 0.
  const recorded: { label: string; result: EvidenceResult<DiscoveryPage<unknown>>; href: string }[] = [
    { label: "Instruments", result: instruments, href: "/instruments" }, { label: "Strategies", result: strategies, href: "/strategies" },
    { label: "Backtests", result: experiments, href: "/backtests" }, { label: "Theses", result: theses, href: "/investments" },
    { label: "Paper orders", result: orders, href: "/paper" },
  ];

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="System status" asOf={overview?.as_of ?? ctx.evidenceTime}
        subtitle={overview
          ? `${working} of ${reported.length} connected parts are in order. Live trading is deliberately unavailable.`
          : "The state of every part of the platform. Live trading is deliberately unavailable."} />

      {!overview ? (
        <StateNotice tone="warning" title="The state of the platform could not be read" className="mb-5">{unreadText(command)} It is not known which parts work.</StateNotice>
      ) : attention.length ? (
        <StateNotice tone="warning" title="Not in order" role="note" className="mb-5">
          {attention.map((state) => `${partOf(state).name}: ${stateWords(state, partOf(state)).toLowerCase()}`).join(". ")}.
        </StateNotice>
      ) : null}

      <section aria-label="Recorded so far" className="ui mb-5 rounded-lg border border-line bg-surface">
        <ul className="ui m-0 grid list-none grid-cols-2 gap-x-2 p-2 sm:grid-cols-3 lg:grid-cols-5">
          {recorded.map(({ label, result, href }) => {
            const page = result.state === "AVAILABLE" ? result.value.page : undefined;
            return (
              <li key={label}>
                <Link href={href} className="ui block h-full rounded-md px-3 py-2 hover:bg-surface-2">
                  <span className="block text-xs text-fg-muted">{label}</span>
                  {page ? <span className="num mt-0.5 block text-lg font-medium text-fg">{page.returned}{page.has_more ? "+" : ""}</span>
                    : <StatusPill status={result.state} wrap className="mt-0.5 text-fg-muted" />}
                </Link>
              </li>
            );
          })}
        </ul>
      </section>

      {overview ? groups.map((group) => (
        <Panel key={group.title} title={group.title} className="mb-5">
          <DataTable caption={group.title} captionHidden ariaLabel={group.title} className="mb-0">
            <thead><tr><th scope="col" className="w-44">Part</th><th scope="col" className="w-44">State</th><th scope="col">What it covers</th><th scope="col" className="w-36">Newest record</th><th scope="col" className="w-40">Details</th></tr></thead>
            <tbody>
              {group.parts.map((part: Part) => {
                const state = byId.get(part.id);
                return (
                  <tr key={part.id} data-part={part.id}>
                    <th scope="row">{part.name}</th>
                    <td className="whitespace-nowrap"><State state={state} part={part} /></td>
                    <td className="min-w-56 text-fg-muted" title={state?.limitations.join(" ") || undefined}>{part.covers}</td>
                    <td>{state?.freshness === "LATEST_PERSISTED_RECORD" && statusMeaning(state.status).kind !== "unavailable" ? <When value={state.as_of} dateOnly /> : null}</td>
                    <td className="whitespace-nowrap">{part.href ? <Link href={part.href} className="text-accent-fg hover:underline">{part.link}</Link> : null}</td>
                  </tr>
                );
              })}
            </tbody>
          </DataTable>
        </Panel>
      )) : null}

      <ProvenancePanel source={overview?.source ?? "Operator overview"} version={overview?.version} asOf={overview?.as_of ?? ctx.evidenceTime}
        limitations={[...(overview ? [`Mode: ${overview.platform_mode}. Live trading: ${overview.live_trading_enabled ? "ENABLED" : "DISABLED"}.`] : []), ...(overview?.limitations ?? []), "A part is not connected when this server has no source for it."]} />
    </div>
  );
}
