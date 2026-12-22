import React from "react";
import type { ActivationReadiness, ReadinessAnswer, StrategyLabStudySummary, TerminalCommand } from "../../lib/data-access";
import { codeWords } from "../../lib/status-language";
import { RecordSection, When } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { StateNotice } from "../../components/ui/panel";
import { CommandConsole, type CommandWindow, type RunningCommand } from "./command-console";
import { commandLabel } from "./command-kinds";
import { ReasonList, State } from "./evidence-words";

/** Command kinds gated by a readiness answer (mirrors READINESS_GATES in research_terminal_commands_v1). */
const COMMAND_GATES: Record<string, ReadinessAnswer["key"]> = {
  STRATEGY_SEARCH: "research_run",
  RESEARCH_WATCH_START: "research_watch",
  PAPER_INCUBATION_START: "paper_incubation",
};

export function blockedCommands(readiness: ActivationReadiness | undefined): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const [kind, key] of Object.entries(COMMAND_GATES)) {
    const answer = readiness?.answers.find((item) => item.key === key);
    if (!answer) out[kind] = ["ACTIVATION_READINESS_UNAVAILABLE"];
    else if (answer.status === "BLOCKED") out[kind] = answer.reasons;
  }
  return out;
}

/** What a command left behind: its reasons as sentences, or its recorded values. The full record is in the tooltip. */
function Outcome({ detail }: { detail: Record<string, unknown> }) {
  const reasons = Array.isArray(detail.reasons) ? detail.reasons.filter((item): item is string => typeof item === "string") : [];
  if (reasons.length) return <ReasonList codes={reasons} />;
  const text = JSON.stringify(detail);
  if (text === "{}") return <span className="text-fg-muted">Nothing recorded</span>;
  const words = Object.entries(detail).map(([key, value]) => {
    const shown = typeof value === "object" ? JSON.stringify(value) : String(value);
    return `${codeWords(key)}: ${/^[0-9a-f]{64}$/.test(shown) ? `${shown.slice(0, 8)}…` : shown}`;
  }).join(", ");
  return <span className="break-words text-xs" title={text}>{words.length > 240 ? `${words.slice(0, 240)}…` : words}</span>;
}

export function CommandsView({ readOnly, readiness, commands, commandsUnavailable, studies }: {
  readOnly: boolean; readiness?: ActivationReadiness; commands?: TerminalCommand[]; commandsUnavailable: string; studies: StrategyLabStudySummary[];
}) {
  const windows: CommandWindow[] = studies.flatMap((study) => study.datasets.map((dataset) => ({
    label: `${study.label}${study.datasets.length > 1 ? `, ${dataset.symbol ?? dataset.dataset_version_id.slice(0, 8)}` : ""}`,
    family: study.strategy_family, dataset: dataset.dataset_version_id,
  })));
  const running: RunningCommand[] = (commands ?? []).filter((command) => command.state === "RUNNING" || command.state === "QUEUED")
    .map((command) => ({ id: command.command_id, kind: command.kind, requestedAt: command.requested_at }));
  return (
    <>
      <RecordSection level={2} title="Queue a command" description="Commands run research jobs on this server, one at a time, and every outcome is recorded. None of them trades or opens the unseen data.">
        {readOnly
          ? <StateNotice title="This version is read only" tone="blocked">Research commands, the test on unseen data and paper trading are turned off here.</StateNotice>
          : <CommandConsole blocked={blockedCommands(readiness)} windows={windows} running={running} />}
        <p className="ui m-0 mt-3 max-w-[80ch] text-xs text-fg-muted">
          The owner&rsquo;s decisions are not made here. The watch list, accounts and their risk limits, and opening the unseen data are recorded with the owner&rsquo;s own key, using <code>scripts/terminal_command.py</code>.
        </p>
      </RecordSection>
      <RecordSection level={2} title="Recent commands">
        {!commands ? <StateNotice title="The commands could not be read" tone="warning">{commandsUnavailable}</StateNotice>
          : !commands.length ? <p className="ui m-0 text-fg-muted">No command is recorded yet.</p> : (
            <DataTable caption="Recent commands" captionHidden ariaLabel="Recent commands" className="mb-0">
              <thead><tr><th scope="col">Command</th><th scope="col">State</th><th scope="col">Requested</th><th scope="col">Outcome</th></tr></thead>
              <tbody>
                {commands.map((command) => (
                  <tr key={command.command_id} title={command.command_id}>
                    <th scope="row" title={JSON.stringify(command.inputs)}>{commandLabel(command.kind) ?? codeWords(command.kind)}</th>
                    <td><State code={command.state} /></td>
                    <td><When value={command.requested_at} /><div className="text-xs text-fg-muted">by {command.requested_by}</div></td>
                    <td><Outcome detail={command.detail} /></td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          )}
      </RecordSection>
    </>
  );
}
